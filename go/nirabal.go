// Package nirabal menilai data pendaftaran yang tampak dummy atau spam.
//
// Acuannya versi Python; keempat bahasa diuji dengan kasus yang sama.
package nirabal

import (
	"encoding/json"
	"fmt"
	"hash/crc32"
	"math"
	"sort"
	"strings"
	"unicode/utf8"
)

// Record adalah satu data pendaftaran. Kunci yang dikenali: merchant, company, nib,
// npwp, email, phone, submitted_at, ip, user_agent, dan device. Semuanya boleh tidak ada.
// Jangan isi user_agent jika tidak dicatat, karena nilai kosong dianggap mencurigakan.
type Record map[string]string

// Evidence adalah satu alasan. Bits positif mengarah ke spam, negatif ke data asli.
type Evidence struct {
	Kind string  `json:"kind"`
	Bits float64 `json:"bits"`
	Text string  `json:"text"`
}

// Result adalah hasil penilaian. PValue bernilai nil jika belum dikalibrasi.
type Result struct {
	Score    int        `json:"score"` // 0-100
	Level    string     `json:"level"` // rendah, sedang, atau tinggi
	PValue   *float64   `json:"p_value"`
	Evidence []Evidence `json:"evidence"`
}

const (
	priorBits  = -6.0
	sharedIP   = 0.5
	junkShare  = 0.3
	slots      = 65_536
	smoothing  = 0.1
	maxLearned = 15.0
	overlap    = 3
)

type tally struct {
	counts map[uint32]int
	total  int
}

func (t *tally) add(slot uint32, n int) {
	if t.counts == nil {
		t.counts = map[uint32]int{}
	}
	t.counts[slot] += n
	t.total += n
}

// Scorer menilai data. Nilai nolnya siap dipakai, tanpa pelatihan. Score aman dipanggil
// dari beberapa goroutine, asalkan Learn dan Calibrate tidak berjalan bersamaan.
type Scorer struct {
	good, bad   tally
	calibration []float64
}

// Score menilai satu data. history boleh nil.
func (s *Scorer) Score(record Record, history *History) Result {
	total, evidence := s.bits(record, history)
	score := int(math.Floor(100/(1+math.Pow(2, -clip(total+priorBits, -50, 50))) + 0.5))
	result := Result{Score: score, Level: "rendah", Evidence: evidence}
	switch {
	case score >= 90:
		result.Level = "tinggi"
	case score >= 30:
		result.Level = "sedang"
	}
	if n := len(s.calibration); n > 0 {
		above := n - sort.SearchFloat64s(s.calibration, total)
		p := float64(1+above) / float64(1+n)
		result.PValue, result.Level = &p, "rendah"
		switch {
		case p <= 0.01:
			result.Level = "tinggi"
		case p <= 0.05:
			result.Level = "sedang"
		}
	}
	sort.SliceStable(evidence, func(i, j int) bool {
		return math.Abs(evidence[i].Bits) > math.Abs(evidence[j].Bits)
	})
	return result
}

// Learn mencatat satu keputusan reviewer. Panggil Calibrate lagi sesudahnya.
func (s *Scorer) Learn(record Record, spam bool) {
	side := &s.good
	if spam {
		side = &s.bad
	}
	for _, slot := range pieces(record) {
		side.add(slot, 1)
	}
	s.calibration = nil
}

// Calibrate mengatur batas dari merchant asli yang tidak dipakai di Learn. Jika Score
// nanti memakai riwayat, berikan riwayat yang sejenis di sini.
func (s *Scorer) Calibrate(accepted []Record, history *History) {
	values := make([]float64, len(accepted))
	for i, record := range accepted {
		values[i], _ = s.bits(record, history)
	}
	sort.Float64s(values)
	s.calibration = values
}

type state struct {
	Asli        map[uint32]int `json:"asli"`
	Spam        map[uint32]int `json:"spam"`
	Calibration []float64      `json:"calibration"`
}

// MarshalJSON menyimpan model. Hasilnya bisa dibaca versi Python, JavaScript, dan PHP.
func (s *Scorer) MarshalJSON() ([]byte, error) {
	out := state{map[uint32]int{}, map[uint32]int{}, []float64{}}
	if s.good.counts != nil {
		out.Asli = s.good.counts
	}
	if s.bad.counts != nil {
		out.Spam = s.bad.counts
	}
	if s.calibration != nil {
		out.Calibration = s.calibration
	}
	return json.Marshal(out)
}

// UnmarshalJSON memuat model yang disimpan dari bahasa mana pun.
func (s *Scorer) UnmarshalJSON(data []byte) error {
	var in state
	if err := json.Unmarshal(data, &in); err != nil {
		return err
	}
	*s = Scorer{calibration: in.Calibration}
	for slot, n := range in.Asli {
		s.good.add(slot, n)
	}
	for slot, n := range in.Spam {
		s.bad.add(slot, n)
	}
	sort.Float64s(s.calibration)
	return nil
}

func (s *Scorer) bits(record Record, history *History) (float64, []Evidence) {
	evidence := gather(record, history)
	if learned := s.learned(record); math.Abs(learned) >= 0.1 {
		kind := "asli"
		if learned > 0 {
			kind = "spam"
		}
		evidence = append(evidence, Evidence{"belajar", learned, "mirip data yang ditandai " + kind})
	}
	total := 0.0
	for _, e := range evidence {
		total += e.Bits
	}
	// Dibulatkan supaya nilai yang seri tetap seri di semua bahasa pemrograman.
	return math.Floor(total*1e9+0.5) / 1e9, evidence
}

// learned adalah naive Bayes multinomial: rasio kemungkinan spam terhadap asli, dalam bit.
func (s *Scorer) learned(record Record) float64 {
	if s.good.total == 0 || s.bad.total == 0 {
		return 0
	}
	perGood := float64(s.good.total) + smoothing*slots
	perBad := float64(s.bad.total) + smoothing*slots
	ratio := 0.0
	for _, slot := range pieces(record) {
		good := float64(s.good.counts[slot]) + smoothing
		bad := float64(s.bad.counts[slot]) + smoothing
		ratio += math.Log2(bad * perGood / (good * perBad))
	}
	return clip(ratio/overlap, -maxLearned, maxLearned)
}

func gather(record Record, history *History) []Evidence {
	found := []Evidence{}
	add := func(kind string, bits float64, text string) {
		found = append(found, Evidence{kind, bits, text})
	}

	nib, npwp := digits(record["nib"]), digits(record["npwp"])
	addNumber := func(kind, raw, body, expected string, valid bool) {
		body = strings.TrimLeft(body, "0")
		switch {
		case raw == "":
		case !valid:
			add(kind, 4, fmt.Sprintf("%d digit, seharusnya %s", len(raw), expected))
		case len(body) < 4:
			add(kind, 20, "hampir semuanya nol")
		default:
			if bits := digitBits(body); bits > 3 {
				add(kind, math.Min(bits, 20), "angkanya berpola, bukan acak")
			}
		}
	}
	addNumber("nib", nib, nib, "13", len(nib) == 13)
	addNumber("npwp", npwp, strings.TrimSuffix(npwp, "000"), "15 atau 16", len(npwp) == 15 || len(npwp) == 16)
	// Nomor cantik lazim dipakai usaha asli, jadi bobot HP dibatasi.
	if phone := nationalPhone(record["phone"]); len(phone) > 3 {
		if bits := digitBits(phone[3:]); bits > 5 {
			add("phone", clip(bits/4, 0, 4), "nomor HP berpola")
		}
	}

	if name := nameOf(record); name != "" {
		// Model campuran: sebagian spam memakai ketikan asal, sisanya nama yang wajar.
		ratio := math.Pow(2, clip(nameBits(name), -50, 12))
		bits, text := math.Log2(junkShare*ratio+1-junkShare), "nama wajar"
		if bits > 0 {
			text = "nama mirip ketikan asal"
		}
		add("nama", bits, text)
		if bits := wordBits(name); bits > 0 {
			add("kata", bits, "nama memakai kata uji coba")
		}
	}

	local, domain := splitEmail(record["email"])
	if parts := strings.Split(local, "."); domain == "gmail.com" && len(parts) >= 3 {
		for _, part := range parts {
			if utf8.RuneCountInString(part) <= 2 {
				add("email", 2, "titik Gmail tidak wajar")
				break
			}
		}
	}
	if first, _, _ := strings.Cut(domain, "."); domain != "" && first == local && !loadTables().domain[domain] {
		add("email", 3, "nama email sama dengan domainnya")
	}

	if history != nil {
		for i, n := range history.shared(record) {
			if n > 0 {
				text := fmt.Sprintf("%s juga dipakai %s usaha lain", identities[i].label, countText(n))
				add("tautan", math.Min(4+2*float64(n), 12), text)
			}
		}
		if n := history.similar(record); n >= 2 {
			add("tautan", 2*float64(n), fmt.Sprintf("namanya mirip %s kiriman lain", countText(n)))
		}
	}

	if value, ok := record["user_agent"]; ok {
		agent := lower(strip(value))
		if agent == "" {
			add("agen", 3, "user agent kosong")
		}
		for _, tool := range loadTables().scripts {
			if strings.Contains(agent, tool) {
				add("agen", 5, "dikirim skrip, bukan browser biasa")
				break
			}
		}
	}
	if history != nil {
		if n := history.sameIP(record); n > 0 {
			text := fmt.Sprintf("%s usaha lain dari IP yang sama dalam 24 jam", countText(n))
			add("ip", math.Min(poissonBits(n, sharedIP), 10), text)
		}
		if n, bits := history.surge(record); bits > 7 {
			add("lonjakan", 3, fmt.Sprintf("%d kiriman dalam satu jam, jauh di atas biasanya", n))
		}
	}
	return found
}

// pieces memotong nama dan email menjadi 2-4 huruf, lalu di-hash supaya teks aslinya
// tidak disimpan.
func pieces(record Record) []uint32 {
	var found []uint32
	hash := func(text string) { found = append(found, crc32.ChecksumIEEE([]byte(text))%slots) }
	cut := func(kind, word string) {
		text := []rune(" " + word + " ")
		for n := 2; n <= 4; n++ {
			for i := 0; i+n <= len(text); i++ {
				hash(kind + ":" + string(text[i:i+n]))
			}
		}
	}
	for _, word := range strings.Fields(cleanName(nameOf(record))) {
		cut("n", word)
	}
	local, domain, _ := strings.Cut(canonicalEmail(record["email"]), "@")
	if local != "" {
		cut("e", local)
	}
	// Gmail dan sejenisnya dipakai spam maupun usaha asli, jadi tidak dipelajari.
	if domain != "" && !loadTables().domain[domain] {
		hash("d:" + domain)
	}
	return found
}

func nameOf(record Record) string {
	merchant, company := record["merchant"], record["company"]
	if merchant != "" && strings.Contains(cleanName(company), cleanName(merchant)) {
		return merchant
	}
	return strip(merchant + " " + company)
}

func countText(n int) string {
	if n >= enough {
		return fmt.Sprintf("%d atau lebih", n)
	}
	return fmt.Sprint(n)
}

func clip(value, low, high float64) float64 { return math.Max(low, math.Min(high, value)) }
