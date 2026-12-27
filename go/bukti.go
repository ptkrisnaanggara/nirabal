package nirabal

import (
	_ "embed"
	"encoding/json"
	"math"
	"strings"
	"sync"
)

//go:embed data.json
var rawData []byte

type following struct {
	counts map[string]int
	total  float64
}

type wordSet map[string]bool

type tables struct {
	language                            map[string]following
	common, legal, test, strong, domain wordSet
	scripts                             []string
}

var loadTables = sync.OnceValue(func() *tables {
	var raw struct {
		Language     map[string]map[string]int `json:"language"`
		CommonWords  []string                  `json:"common_words"`
		LegalWords   []string                  `json:"legal_words"`
		TestWords    []string                  `json:"test_words"`
		StrongWords  []string                  `json:"strong_words"`
		FreeDomains  []string                  `json:"free_domains"`
		ScriptAgents []string                  `json:"script_agents"`
	}
	if err := json.Unmarshal(rawData, &raw); err != nil {
		panic("nirabal: data.json rusak: " + err.Error())
	}
	t := &tables{language: make(map[string]following, len(raw.Language)), scripts: raw.ScriptAgents}
	for context, counts := range raw.Language {
		total := 0
		for _, n := range counts {
			total += n
		}
		t.language[context] = following{counts, float64(total)}
	}
	for _, x := range []struct {
		set   *wordSet
		words []string
	}{
		{&t.common, raw.CommonWords}, {&t.legal, raw.LegalWords}, {&t.test, raw.TestWords},
		{&t.strong, raw.StrongWords}, {&t.domain, raw.FreeDomains},
	} {
		*x.set = make(wordSet, len(x.words))
		for _, word := range x.words {
			(*x.set)[word] = true
		}
	}
	return t
})

// lower mengecilkan A-Z saja, supaya hasilnya sama di semua bahasa pemrograman.
func lower(text string) string {
	b := []byte(text)
	for i, c := range b {
		if c >= 'A' && c <= 'Z' {
			b[i] = c + 'a' - 'A'
		}
	}
	return string(b)
}

func strip(text string) string { return strings.Trim(text, " \t\r\n") }

func digits(text string) string {
	b := make([]byte, 0, 24)
	for i := 0; i < len(text); i++ {
		if text[i] >= '0' && text[i] <= '9' {
			b = append(b, text[i])
		}
	}
	return string(b)
}

func nationalPhone(text string) string {
	number := digits(text)
	for {
		switch {
		case strings.HasPrefix(number, "0"):
			number = number[1:]
		case strings.HasPrefix(number, "62"):
			number = number[2:]
		default:
			return number
		}
	}
}

func cleanName(text string) string {
	words := strings.FieldsFunc(lower(text), func(r rune) bool {
		return (r < 'a' || r > 'z') && (r < '0' || r > '9')
	})
	kept := words[:0]
	for _, word := range words {
		if !loadTables().legal[word] {
			kept = append(kept, word)
		}
	}
	return strings.Join(kept, " ")
}

func splitEmail(email string) (local, domain string) {
	local, domain, _ = strings.Cut(lower(strip(email)), "@")
	return local, domain
}

// canonicalEmail menyamakan alias Gmail, yang mengabaikan titik dan teks setelah +.
func canonicalEmail(email string) string {
	local, domain := splitEmail(email)
	if domain == "gmail.com" || domain == "googlemail.com" {
		local, _, _ = strings.Cut(local, "+")
		local, domain = strings.ReplaceAll(local, ".", ""), "gmail.com"
	}
	if domain == "" {
		return ""
	}
	return local + "@" + domain
}

// predictors meramal digit berikutnya: digit sejauh lag sebelumnya, ditambah step.
var predictors = [...]struct{ lag, step int }{
	{1, 0}, {1, 1}, {1, -1}, {2, 0}, {2, 1}, {3, 0}, {3, 1}, {3, -1}, {4, 0}, {4, 1}, {5, 0},
}

const (
	hitChance    = 0.91
	switchChance = 0.05
	zeroRun      = 0.3
	order        = 5
	alphabet     = 38
)

// digitBits menghitung penghematan bit jika angka ditulis sebagai pola, bukan digit
// acak. Untuk digit acak, peluang mendapat >= b bit paling besar 2^-b.
func digitBits(number string) float64 {
	if len(number) < 4 {
		return 0
	}
	const size = float64(len(predictors))
	var share, chance [len(predictors)]float64
	for k := range share {
		share[k] = 1 / size
	}
	bits, zeros := 0.0, 0.0
	for i := 1; i < len(number); i++ {
		digit, total := int(number[i]-'0'), 0.0
		for k, p := range predictors {
			switch {
			case i < p.lag:
				chance[k] = 0.1
			case (int(number[i-p.lag]-'0')+p.step+10)%10 == digit:
				chance[k] = hitChance
			default:
				chance[k] = 0.01
			}
			total += share[k] * chance[k]
		}
		bits += math.Log2(total) + math.Log2(10)
		if number[i-1] == '0' {
			if digit == 0 {
				zeros += math.Log2(zeroRun * 10)
			} else {
				zeros += math.Log2((1 - zeroRun) / 9 * 10)
			}
		}
		for k := range share {
			share[k] = (1-switchChance)*share[k]*chance[k]/total + switchChance/size
		}
	}
	return bits - math.Max(zeros, 0)
}

// languageProbability adalah peluang satu huruf menurut model nama Indonesia (Witten-Bell).
func languageProbability(history, char string) float64 {
	p := 1.0 / alphabet
	for n := 0; n < order && n <= len(history); n++ {
		f, ok := loadTables().language[history[len(history)-n:]]
		if !ok {
			break
		}
		kinds := float64(len(f.counts))
		p = (float64(f.counts[char]) + kinds*p) / (f.total + kinds)
	}
	return p
}

var keyboard = [...]string{"qwertyuiop", "asdfghjkl", "zxcvbnm"}

func neighbours(char byte) string {
	for r, row := range keyboard {
		i := strings.IndexByte(row, char)
		if i < 0 {
			continue
		}
		near := ""
		for _, other := range []int{r, r - 1, r + 1} {
			if other >= 0 && other < len(keyboard) {
				line := keyboard[other]
				from, to := max(0, i-1), min(len(line), i+2)
				if from < to {
					near += line[from:to]
				}
			}
		}
		return near
	}
	return ""
}

// junkProbability memodelkan ketikan asal: huruf acak, tombol berdekatan, atau pengulangan.
func junkProbability(previous, char byte) float64 {
	p := 0.45 / 38
	if near := neighbours(previous); near == "" {
		p += 0.45 / 38
	} else if strings.IndexByte(near, char) >= 0 {
		p += 0.45 / float64(len(near))
	}
	if char == previous {
		p += 0.10
	}
	return p
}

// nameBits adalah rasio kemungkinan "ketikan asal" terhadap "nama usaha atau orang Indonesia".
func nameBits(name string) float64 {
	text := "^" + cleanName(name) + "$"
	bits := 0.0
	for i := 1; i < len(text); i++ {
		p := languageProbability(text[max(0, i-4):i], text[i:i+1])
		bits += math.Log2(junkProbability(text[i-1], text[i]) / p)
	}
	return bits
}

func wordBits(name string) float64 {
	bits := 0.0
	for _, word := range strings.FieldsFunc(lower(name), func(r rune) bool { return r < 'a' || r > 'z' }) {
		if loadTables().strong[word] {
			return 7
		}
		if loadTables().test[word] {
			bits = 3
		}
	}
	return bits
}

type gramSet map[string]struct{}

// distinctive memotong kata yang khas menjadi 3 huruf. Tanpa membuang kata umum, semua
// "... Asset Management" tampak mirip. Nama harus sudah melewati cleanName.
func distinctive(name string) gramSet {
	var words []string
	for _, word := range strings.Fields(name) {
		if !loadTables().common[word] {
			words = append(words, word)
		}
	}
	grams := gramSet{}
	if len(words) > 0 {
		text := "  " + strings.Join(words, " ") + " "
		for i := 0; i+3 <= len(text); i++ {
			grams[text[i:i+3]] = struct{}{}
		}
	}
	return grams
}

func similarity(a, b gramSet) float64 {
	if len(a) == 0 || len(b) == 0 {
		return 0
	}
	both := 0
	for gram := range a {
		if _, ok := b[gram]; ok {
			both++
		}
	}
	return float64(both) / float64(len(a)+len(b)-both)
}
