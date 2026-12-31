/** EventSource de mentira para las pruebas: la prueba decide cuándo abre, falla o manda algo. */
export class FuenteFalsa {
  static todas: FuenteFalsa[] = [];
  static CLOSED = 2;
  static instalar() {
    FuenteFalsa.todas = [];
    (globalThis as { EventSource?: unknown }).EventSource = FuenteFalsa;
  }
  static ultima() {
    return FuenteFalsa.todas[FuenteFalsa.todas.length - 1];
  }

  readyState = 0;
  onopen: (() => void) | null = null;
  onerror: (() => void) | null = null;
  private oyentes = new Map<string, ((e: { data: string; lastEventId: string }) => void)[]>();
  constructor(public url: string) {
    FuenteFalsa.todas.push(this);
  }
  addEventListener(tipo: string, f: (e: { data: string; lastEventId: string }) => void) {
    this.oyentes.set(tipo, [...(this.oyentes.get(tipo) ?? []), f]);
  }
  close() {
    this.readyState = 2;
  }
  abrir() {
    this.readyState = 1;
    this.onopen?.();
    this.mandar("listo");
  }
  mandar(tipo: string, datos: unknown = {}, id = "") {
    this.oyentes.get(tipo)?.forEach((f) => f({ data: JSON.stringify(datos), lastEventId: id }));
  }
  /** Corte de red: el navegador reintenta solo. */
  fallar() {
    this.readyState = 0;
    this.onerror?.();
  }
  /** Respuesta distinta de 200: el navegador se rinde. */
  cerrarse() {
    this.readyState = 2;
    this.onerror?.();
  }
}
