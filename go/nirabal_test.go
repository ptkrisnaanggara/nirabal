package nirabal

import (
	"encoding/json"
	"math"
	"os"
	"reflect"
	"strings"
	"sync"
	"testing"
	"time"
)

type item struct {
	Record   Record
	Score    int
	Level    string
	PValue   *float64 `json:"p_value"`
	Evidence [][3]any
}

type sharedCases struct {
	Times     [][2]any
	Addresses [][2]string
	Single    []item
	Stream    []item
	Trained   struct {
		Learned  [][2]json.RawMessage
		Accepted []Record
		Model    json.RawMessage
		Probes   []item
	}
}

func load(t *testing.T) sharedCases {
	t.Helper()
	raw, err := os.ReadFile("../spec/cases.json")
	if err != nil {
		t.Skip("spec/cases.json hanya ada di repo")
	}
	var cases sharedCases
	if err := json.Unmarshal(raw, &cases); err != nil {
		t.Fatal(err)
	}
	return cases
}

func check(t *testing.T, got Result, want item) {
	t.Helper()
	same := got.Score == want.Score && got.Level == want.Level && len(got.Evidence) == len(want.Evidence) &&
		reflect.DeepEqual(got.PValue, want.PValue)
	for i := 0; same && i < len(got.Evidence); i++ {
		g, w := got.Evidence[i], want.Evidence[i]
		same = g.Kind == w[0] && math.Abs(g.Bits-w[1].(float64)) < 1e-8 && g.Text == w[2]
	}
	if !same {
		t.Errorf("%v\n dapat %+v\n harus %+v", want.Record, got, want)
	}
}

func TestTimesAndAddresses(t *testing.T) {
	cases := load(t)
	for _, c := range cases.Times {
		got, ok := parseTime(c[0].(string))
		if want, valid := c[1].(float64); ok != valid || got != want {
			t.Errorf("parseTime(%q) = %v, %v; harus %v", c[0], got, ok, c[1])
		}
	}
	for _, c := range cases.Addresses {
		if got := network(c[0]); got != c[1] {
			t.Errorf("network(%q) = %q; harus %q", c[0], got, c[1])
		}
	}
}

func TestSharedCases(t *testing.T) {
	cases := load(t)
	var scorer Scorer
	for _, c := range cases.Single {
		check(t, scorer.Score(c.Record, nil), c)
	}
	history := NewHistory()
	for _, c := range cases.Stream {
		check(t, scorer.Score(c.Record, history), c)
		history.Add(c.Record)
	}
	if history.Len() != len(cases.Stream) {
		t.Errorf("Len = %d", history.Len())
	}
}

func TestLearningAndModelFromPython(t *testing.T) {
	trained := load(t).Trained
	var scorer, loaded Scorer
	for _, row := range trained.Learned {
		var record Record
		var spam bool
		if json.Unmarshal(row[0], &record) != nil || json.Unmarshal(row[1], &spam) != nil {
			t.Fatal("baris belajar rusak")
		}
		scorer.Learn(record, spam)
	}
	history := NewHistory(trained.Accepted...)
	scorer.Calibrate(trained.Accepted, history)
	if err := json.Unmarshal(trained.Model, &loaded); err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(scorer.good, loaded.good) || !reflect.DeepEqual(scorer.bad, loaded.bad) {
		t.Error("hasil belajar berbeda dari model Python")
	}
	for _, c := range trained.Probes {
		check(t, scorer.Score(c.Record, history), c)
		check(t, loaded.Score(c.Record, history), c)
	}
}

func TestEmptyModel(t *testing.T) {
	raw, err := json.Marshal(&Scorer{})
	if string(raw) != `{"asli":{},"spam":{},"calibration":[]}` || err != nil {
		t.Errorf("%s %v", raw, err)
	}
}

func TestConcurrentUse(t *testing.T) {
	var scorer Scorer
	var wait sync.WaitGroup
	history := NewHistory()
	record := Record{"company": "PT Sinar Kopi", "submitted_at": "2026-12-27", "ip": "36.68.1.7"}
	for i := 0; i < 8; i++ {
		wait.Add(1)
		go func() {
			defer wait.Done()
			for j := 0; j < 50; j++ {
				scorer.Score(record, history)
				history.Add(record)
			}
		}()
	}
	wait.Wait()
	if history.Len() != 400 {
		t.Errorf("Len = %d", history.Len())
	}
}

func TestLongInput(t *testing.T) {
	start := time.Now()
	for _, unit := range []string{"a1. @", "\xff\xfe@."} {
		record := Record{}
		for _, field := range []string{"company", "nib", "npwp", "email", "phone", "ip", "submitted_at"} {
			record[field] = strings.Repeat(unit, 20_000)
		}
		var scorer Scorer
		scorer.Learn(record, true)
		scorer.Score(record, NewHistory(record))
	}
	if time.Since(start) > 5*time.Second {
		t.Error("terlalu lambat")
	}
}
