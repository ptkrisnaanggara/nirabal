package nirabal

import (
	"fmt"
	"math"
	"net/netip"
	"regexp"
	"sort"
	"strconv"
	"strings"
	"sync"
	"time"
)

const (
	hour             = 3600.0
	ipWindow         = 24 * hour
	nameWindow       = 7 * 24 * hour
	baselineHours    = 7 * 24
	minBaselineHours = 3 * 24
	similarEnough    = 0.5
	recentNames      = 2000
	enough           = 5
)

var identities = []struct {
	field, label string
	normalize    func(string) string
}{
	{"email", "email", canonicalEmail},
	{"phone", "nomor HP", nationalPhone},
	{"nib", "NIB", digits},
	{"npwp", "NPWP", digits},
	{"device", "perangkat", strip},
}

var (
	isoTime = regexp.MustCompile(`^([0-9]{4}-[0-9]{2}-[0-9]{2})(?:[T ]([0-9]{2}):([0-9]{2})` +
		`(?::([0-9]{2})(\.[0-9]{1,9})?)?(Z|[+-][0-9]{2}:?[0-9]{2})?)?$`)
	epochTime = regexp.MustCompile(`^-?[0-9]{1,15}(?:\.[0-9]{1,9})?$`)
)

// parseTime membaca ISO 8601 atau detik epoch. Waktu tanpa zona dianggap UTC.
func parseTime(value string) (seconds float64, ok bool) {
	text := strip(value)
	if epochTime.MatchString(text) {
		seconds, err := strconv.ParseFloat(text, 64)
		return seconds, err == nil
	}
	match := isoTime.FindStringSubmatch(text)
	if match == nil {
		return 0, false
	}
	day, err := time.Parse("2006-01-02", match[1])
	hours, minutes, secs := number(match[2]), number(match[3]), number(match[4])
	if err != nil || day.Year() == 0 || hours > 23 || minutes > 59 || secs > 59 {
		return 0, false
	}
	fraction, _ := strconv.ParseFloat("0"+match[5], 64)
	seconds = float64(day.Unix()) + hours*hour + minutes*60 + secs + fraction
	if zone := match[6]; zone != "" && zone != "Z" {
		offset := number(zone[1:3])*hour + number(zone[len(zone)-2:])*60
		if zone[0] == '-' {
			offset = -offset
		}
		seconds -= offset
	}
	return seconds, true
}

func number(text string) float64 {
	n, _ := strconv.Atoi(text)
	return float64(n)
}

var internalBlocks = func() []netip.Prefix {
	var blocks []netip.Prefix
	for _, block := range strings.Fields("0.0.0.0/8 10.0.0.0/8 100.64.0.0/10 127.0.0.0/8 169.254.0.0/16 " +
		"172.16.0.0/12 192.168.0.0/16 ::/64 fc00::/7 fe80::/10") {
		blocks = append(blocks, netip.MustParsePrefix(block))
	}
	return blocks
}()

// network mengembalikan IPv4 apa adanya dan IPv6 per /64, karena satu pelanggan mendapat
// satu blok. Alamat jaringan dalam biasanya milik proxy sendiri, jadi menjadi teks kosong.
func network(value string) string {
	address, err := netip.ParseAddr(strip(value))
	if err != nil || address.Zone() != "" {
		return ""
	}
	address = address.Unmap()
	for _, block := range internalBlocks {
		if block.Contains(address) {
			return ""
		}
	}
	if address.Is4() {
		return address.String()
	}
	bytes := address.As16()
	return fmt.Sprintf("%x/64", bytes[:8])
}

func companyOf(record Record) string {
	if company := record["company"]; company != "" {
		return cleanName(company)
	}
	return cleanName(record["merchant"])
}

type visit struct {
	time   float64
	number int
}

// History adalah riwayat kiriman yang diindeks, supaya pencarian tetap cepat saat
// datanya banyak. Aman dipakai dari beberapa goroutine.
type History struct {
	mu     sync.RWMutex
	size   int
	names  map[string]int
	grams  []gramSet
	seen   [][]float64
	byGram map[string][]int
	byKey  map[[2]string][]int
	byIP   map[string][]visit
	times  []float64
}

// NewHistory membuat riwayat dari kiriman yang sudah ada.
func NewHistory(records ...Record) *History {
	h := &History{
		names: map[string]int{}, byGram: map[string][]int{},
		byKey: map[[2]string][]int{}, byIP: map[string][]visit{},
	}
	for _, record := range records {
		h.Add(record)
	}
	return h
}

// Len mengembalikan jumlah kiriman yang dicatat.
func (h *History) Len() int {
	h.mu.RLock()
	defer h.mu.RUnlock()
	return h.size
}

// Add mencatat satu kiriman. Panggil setelah kiriman itu dinilai.
func (h *History) Add(record Record) {
	h.mu.Lock()
	defer h.mu.Unlock()
	h.size++
	name := companyOf(record)
	id, known := h.names[name]
	if !known {
		id = len(h.grams)
		h.names[name] = id
		h.grams = append(h.grams, distinctive(name))
		h.seen = append(h.seen, nil)
		for gram := range h.grams[id] {
			h.byGram[gram] = append(h.byGram[gram], id)
		}
	}
	for _, identity := range identities {
		value := identity.normalize(record[identity.field])
		if value == "" {
			continue
		}
		key := [2]string{identity.field, value}
		owners := h.byKey[key]
		present := false
		for _, owner := range owners {
			present = present || owner == id
		}
		// Satu lebih banyak dari yang dibutuhkan, karena usaha sendiri tidak dihitung.
		if !present && len(owners) <= enough {
			h.byKey[key] = append(owners, id)
		}
	}
	now, ok := parseTime(record["submitted_at"])
	if !ok {
		return
	}
	h.times = insertTime(h.times, now)
	h.seen[id] = insertTime(h.seen[id], now)
	if ip := network(record["ip"]); ip != "" {
		rows := append(h.byIP[ip], visit{now, id})
		for i := len(rows) - 1; i > 0 && rows[i-1].time > now; i-- {
			rows[i-1], rows[i] = rows[i], rows[i-1]
		}
		h.byIP[ip] = rows
	}
}

func insertTime(list []float64, value float64) []float64 {
	list = append(list, value)
	for i := len(list) - 1; i > 0 && list[i-1] > value; i-- {
		list[i-1], list[i] = list[i], list[i-1]
	}
	return list
}

func (h *History) idOf(record Record) int {
	if id, ok := h.names[companyOf(record)]; ok {
		return id
	}
	return -1
}

// shared menghitung usaha lain per identitas yang sama, paling banyak 5. Urutannya sama
// dengan identities.
func (h *History) shared(record Record) []int {
	h.mu.RLock()
	defer h.mu.RUnlock()
	me := h.idOf(record)
	counts := make([]int, len(identities))
	for i, identity := range identities {
		value := identity.normalize(record[identity.field])
		if value == "" {
			continue
		}
		for _, owner := range h.byKey[[2]string{identity.field, value}] {
			if owner != me && counts[i] < enough {
				counts[i]++
			}
		}
	}
	return counts
}

// similar menghitung usaha terbaru lain yang namanya mirip, paling banyak 5.
func (h *History) similar(record Record) int {
	h.mu.RLock()
	defer h.mu.RUnlock()
	grams := distinctive(companyOf(record))
	me, oldest := h.idOf(record), len(h.grams)-recentNames
	now, timed := parseTime(record["submitted_at"])
	rarest := make([]string, 0, len(grams))
	for gram := range grams {
		rarest = append(rarest, gram)
	}
	sort.Slice(rarest, func(i, j int) bool {
		a, b := rarest[i], rarest[j]
		if x, y := len(h.byGram[a]), len(h.byGram[b]); x != y {
			return x < y
		}
		return a < b
	})
	// Nama yang mirip pasti memuat salah satu dari beberapa potongan terlangka.
	needed := len(grams) - int(math.Ceil(similarEnough*float64(len(grams)))) + 1
	checked, found := map[int]bool{}, 0
	for _, gram := range rarest[:min(needed, len(rarest))] {
		numbers := h.byGram[gram]
		for i := len(numbers) - 1; i >= 0 && numbers[i] >= oldest; i-- {
			id := numbers[i]
			if id == me || checked[id] {
				continue
			}
			checked[id] = true
			if (!timed || h.active(id, now)) && similarity(grams, h.grams[id]) >= similarEnough {
				if found++; found == enough {
					return found
				}
			}
		}
	}
	return found
}

// active melaporkan apakah sebuah usaha mengirim dalam tujuh hari sebelum now.
func (h *History) active(id int, now float64) bool {
	seen := h.seen[id]
	last := sort.Search(len(seen), func(i int) bool { return seen[i] > now })
	return len(seen) == 0 || (last > 0 && seen[last-1] >= now-nameWindow)
}

// sameIP menghitung usaha lain dari IP yang sama dalam 24 jam terakhir, paling banyak 5.
func (h *History) sameIP(record Record) int {
	now, ok := parseTime(record["submitted_at"])
	ip := network(record["ip"])
	if !ok || ip == "" {
		return 0
	}
	h.mu.RLock()
	defer h.mu.RUnlock()
	rows, me := h.byIP[ip], h.idOf(record)
	others := map[int]bool{}
	for i := sort.Search(len(rows), func(i int) bool { return rows[i].time > now }) - 1; i >= 0; i-- {
		if rows[i].time < now-ipWindow || len(others) == enough {
			break
		}
		if rows[i].number != me {
			others[rows[i].number] = true
		}
	}
	return len(others)
}

// surge menghitung kiriman satu jam terakhir dan keanehannya dalam bit, dibandingkan
// dengan jumlah per jam selama tujuh hari sebelumnya.
func (h *History) surge(record Record) (count int, bits float64) {
	now, ok := parseTime(record["submitted_at"])
	h.mu.RLock()
	defer h.mu.RUnlock()
	if !ok || len(h.times) == 0 {
		return 0, 0
	}
	hours := int(math.Min(baselineHours, math.Trunc((now-h.times[0])/hour)-1))
	if hours < minBaselineHours {
		return 0, 0
	}
	past := make([]float64, 0, hours)
	edge := sort.SearchFloat64s(h.times, now)
	for i := 1; i < hours+2; i++ {
		next := sort.SearchFloat64s(h.times, now-float64(i)*hour)
		if i == 1 {
			count = edge - next
		} else {
			past = append(past, float64(edge-next))
		}
		edge = next
	}
	sum, variance := 0.0, 0.0
	for _, c := range past {
		sum += c
	}
	mean := math.Max(sum/float64(len(past)), 0.1)
	for _, c := range past {
		variance += (c - mean) * (c - mean)
	}
	return count, -math.Log2(math.Max(tail(count, mean, variance/float64(len(past))), 1e-12))
}

// tail adalah peluang mendapat paling sedikit count pada sebaran binomial negatif.
func tail(count int, mean, variance float64) float64 {
	size := mean * mean / math.Max(variance-mean, mean*0.01)
	keep := size / (size + mean)
	term, below := math.Pow(keep, size), 0.0
	for k := 0.0; k < float64(count); k++ {
		below += term
		term *= (k + size) / (k + 1) * (1 - keep)
		if term < 1e-15 && k > mean {
			break
		}
	}
	return math.Max(0, 1-below)
}

// poissonBits adalah keanehan count kejadian jika rata-ratanya mean, dalam bit.
func poissonBits(count int, mean float64) float64 {
	term, below := math.Exp(-mean), 0.0
	for k := 0; k < count; k++ {
		below += term
		term *= mean / float64(k+1)
	}
	return -math.Log2(math.Max(1-below, 1e-12))
}
