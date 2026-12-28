// site/nirabal adalah tautan ke js/src, jadi demonya selalu memakai library yang asli.
import { History, Scorer } from './nirabal/index.js';

const $ = (id) => document.getElementById(id);
const fields = ['company', 'nib', 'npwp', 'email', 'phone'];
const samples = [
  fields.map((id) => $(id).defaultValue),
  ['asdfgh qwerty', '9120304718265', '0418273640915000', 'asdfgh@gmail.com', '081273649182'],
  ['PT Sinar Kopi Nusantara', '9120304718265', '0418273640915000', 'halo@sinarkopi.example', '081273649182'],
  ['CV Mitra Tani Abadi', '8213057496130', '0729461805327000', 'mitratani88@gmail.com', '085719302846', true],
];
const names = { nib: 'NIB: ', npwp: 'NPWP: ' };
const scorer = new Scorer();
const sameDevice = new History(
  ['Batik Lestari', 'Bengkel Harapan', 'Roti Kenanga', 'Mebel Jati'].map((company) => ({ company, device: 'demo' })),
);

function reason({ kind, bits, text }) {
  const row = document.createElement('li');
  const bar = document.createElement('i');
  const value = document.createElement('em');
  const label = (names[kind] ?? '') + text;
  row.className = bits < 0 ? 'ok' : '';
  bar.style.setProperty('--w', Math.min(Math.abs(bits) * 5, 100));
  value.textContent = (bits < 0 ? '−' : '+') + Math.abs(bits).toFixed(1).replace('.', ',');
  row.append(label[0].toUpperCase() + label.slice(1), bar, value);
  return row;
}

function render() {
  const record = Object.fromEntries(fields.map((id) => [id, $(id).value]));
  if ($('device').checked) record.device = 'demo';
  const { score, level, evidence } = scorer.score(record, sameDevice);
  $('score').textContent = score;
  $('level').textContent = `Risiko ${level}`;
  $('stamp').dataset.l = level;
  const rows = evidence.map(reason);
  $('why').replaceChildren(...(rows.length ? rows : ['Belum ada yang bisa dinilai.']));
}

const buttons = [...$('samples').children];
buttons.forEach((button, index) => {
  button.addEventListener('click', () => {
    fields.forEach((id, i) => { $(id).value = samples[index][i]; });
    $('device').checked = samples[index][5] ?? false;
    for (const other of buttons) other.setAttribute('aria-pressed', String(other === button));
    render();
  });
});
$('form').addEventListener('input', render);
$('form').addEventListener('submit', (event) => event.preventDefault());
$('samples').hidden = false;
render();

for (const button of document.querySelectorAll('.get button')) {
  button.addEventListener('click', async () => {
    try {
      await navigator.clipboard.writeText(button.previousElementSibling.textContent);
      button.textContent = 'Tersalin';
    } catch {
      getSelection().selectAllChildren(button.previousElementSibling);
      button.textContent = 'Terpilih';
    }
    setTimeout(() => { button.textContent = 'Salin'; }, 2000);
  });
}
