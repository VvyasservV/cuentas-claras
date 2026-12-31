/** jsdom todavía no sabe abrir <dialog>; esto imita lo que las pruebas necesitan. */
export function instalarDialogo() {
  const p = HTMLDialogElement.prototype;
  p.showModal = function () {
    this.setAttribute("open", "");
  };
  p.close = function () {
    this.removeAttribute("open");
  };
}
