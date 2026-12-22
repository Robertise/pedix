// The numbers offered as tap-to-call. English readers may be anywhere, so their buttons name the country.
const NUMBERS = {
  vi: [{ number: '115', place: null }],
  en: [{ number: '115', place: 'Vietnam' }, { number: '911', place: 'US' }],
}

export const emergencyNumbers = (lang) => NUMBERS[lang] || NUMBERS.en
