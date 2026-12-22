// Shared by the k6 scripts: a pool of believable flood messages, and the address of the API.

export const BASE = __ENV.BASE_URL || "http://api:8000";
export const API = `${BASE}/api/v1`;
export const WEBHOOK_SECRET = __ENV.WEBHOOK_SECRET || "local-dev-webhook-secret-change-me";

// Areas the gazetteer knows, so the worker's geocoder has something to find.
const AREAS = [
  "Velachery", "Pallikaranai", "Mudichur", "Tambaram", "Perumbakkam", "Semmencherry",
  "Saidapet", "Kotturpuram", "Manali", "Ennore", "Madipakkam", "Adyar", "Thoraipakkam",
  "Perungudi", "Vyasarpadi", "Pulianthope", "Mylapore", "Porur", "Kolathur", "Anna Nagar",
];

const TEMPLATES = [
  (a, n, s) => `Water at chest level at ${s} Street, ${a}. ${n} people stuck upstairs, no food since morning`,
  (a, n, s) => `${a} ${s} cross street la thanni romba adhigam, ${n} per irukkom, help venum`,
  (a, n, s) => `Need boat urgently near ${s} Main Road ${a}, elderly woman and ${n} children, water rising`,
  (a, n, s) => `${a}, house ${s}: no drinking water, ${n} of us, one pregnant lady, please send water cans`,
  (a, n, s) => `எங்கள் வீட்டில் தண்ணீர் புகுந்துவிட்டது, ${a} ${s}வது தெரு, ${n} பேர் இருக்கிறோம்`,
  (a, n, s) => `Medical help needed at ${s} Colony, ${a}. Diabetic patient, insulin finished, ${n} family members`,
  (a, n, s) => `Ground floor flooded, ${a} near bus stand ${s}. ${n} people can walk, need shelter tonight`,
  (a, n, s) => `Please evacuate ${n} people from ${s} Nagar, ${a}. Water above waist, a child has fever`,
  (a, n, s) => `${a} la current illa, thanni ${s} feet, ${n} members, food venum`,
  (a, n, s) => `Rescue needed: ${n} stranded on terrace, ${s}/2 Lake View Road, ${a}, water level is chest`,
];

// Deterministic, so the same iteration always makes the same message.
function pick(list, n) {
  return list[(n * 2654435761) % list.length];
}

export function message(n) {
  const area = pick(AREAS, n + 7);
  const people = (n % 6) + 1;
  const street = (n % 97) + 1;
  return TEMPLATES[(n >> 1) % TEMPLATES.length](area, people, street);
}

// "+91 90000 0xxxx": made-up numbers only.
export function phone(n) {
  return `+91 90000 0${String(n % 10000).padStart(4, "0")}`;
}

// A different visitor address per iteration, for the per-address limit on the form.
export function visitor(n) {
  return `10.${(n >> 16) & 255}.${(n >> 8) & 255}.${n & 255}`;
}
