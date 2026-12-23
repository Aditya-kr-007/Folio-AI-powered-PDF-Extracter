// Support browsers without the typed array hex conversion used by PDF.js.
if (!Uint8Array.prototype.toHex) {
  Object.defineProperty(Uint8Array.prototype, "toHex", {
    configurable: true, writable: true,
    value() { return Array.from(this, n => n.toString(16).padStart(2, "0")).join(""); }
  });
}
