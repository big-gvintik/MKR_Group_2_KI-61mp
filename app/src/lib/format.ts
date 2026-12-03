const nf = new Intl.NumberFormat("uk-UA");
export const num = (v: number) => nf.format(Math.round(v));
export const pct = (v: number, digits = 1) => `${(v * 100).toFixed(digits).replace(".", ",")} %`;
export const dec = (v: number, digits = 2) => v.toFixed(digits).replace(".", ",");
export const time = (ts: number) => new Date(ts).toLocaleTimeString("uk-UA");

export function bytes(v: number): string {
  const units = ["Б", "КБ", "МБ", "ГБ", "ТБ"];
  let i = 0;
  while (v >= 1024 && i < units.length - 1) { v /= 1024; i++; }
  return `${i ? dec(v, 1) : Math.round(v)} ${units[i]}`;
}

export function duration(ms: number): string {
  if (ms < 1) return `${Math.round(ms * 1000)} мкс`;
  if (ms < 1000) return `${Math.round(ms)} мс`;
  return `${dec(ms / 1000, 1)} с`;
}

/** Українська множина: plural(5, "загроза", "загрози", "загроз"). */
export function plural(n: number, one: string, few: string, many: string): string {
  const a = n % 10, b = n % 100;
  if (a === 1 && b !== 11) return one;
  return a >= 2 && a <= 4 && (b < 12 || b > 14) ? few : many;
}

export const protocol = (p: number) => ({ 6: "TCP", 17: "UDP", 0: "IP" })[p] ?? `№ ${p}`;

const SERVICES: Record<number, string> = {
  20: "FTP", 21: "FTP", 22: "SSH", 25: "Пошта", 53: "DNS", 80: "Вебсайт", 88: "Kerberos", 110: "Пошта", 123: "Час (NTP)",
  137: "NetBIOS", 138: "NetBIOS", 139: "Спільні файли", 143: "Пошта", 389: "LDAP", 443: "Захищений сайт", 444: "Порт 444",
  445: "Спільні файли", 465: "Пошта", 587: "Пошта", 993: "Пошта", 1900: "Пошук пристроїв", 3306: "База даних",
  3389: "Віддалений стіл", 5353: "Пошук пристроїв", 8080: "Вебсайт",
};
/** Назва за портом призначення, а для відповідей сервера – за портом джерела. */
export const service = (dstPort: number, srcPort: number) => SERVICES[dstPort] ?? SERVICES[srcPort] ?? `Порт ${dstPort}`;

export function isLocal(ip: string): boolean {
  return /^(10\.|127\.|192\.168\.|169\.254\.|172\.(1[6-9]|2\d|3[01])\.|fe80:|f[cd])/i.test(ip);
}
