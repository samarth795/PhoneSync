import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { Coffee, ExternalLink, Loader2, X } from "lucide-react";

const PRESET_AMOUNTS = [49, 99, 199];
// Absolute URL: the app itself runs on localhost, so a relative /api path
// would never reach the worker that generates the QR code.
const qrUrl = (amount) =>
  `https://getphonesync.pages.dev/api/coffee-qr?amount=${encodeURIComponent(amount)}`;

export function CoffeeModal({ onClose }) {
  const [selected, setSelected] = useState(99);
  const [custom, setCustom] = useState("");
  const [qrState, setQrState] = useState("loading"); // loading | ready | error

  const customAmount = Number(custom);
  const amount =
    selected === "custom"
      ? Number.isInteger(customAmount) && customAmount >= 1 && customAmount <= 100000
        ? customAmount
        : null
      : selected;

  useEffect(() => {
    setQrState("loading");
  }, [amount]);

  useEffect(() => {
    const onKey = (e) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return createPortal(
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Buy me a coffee"
      className="fade-in fixed inset-0 z-[70] flex items-center justify-center bg-black/45 p-4 backdrop-blur-md"
      onClick={onClose}
    >
      <div
        className="glass rise-in w-full max-w-[400px] rounded-[28px] p-6 text-center"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start gap-3 text-left">
          <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-[14px] bg-amber-500/15 text-amber-600 dark:text-amber-400">
            <Coffee size={21} />
          </div>
          <div className="min-w-0 flex-1">
            <h3 className="text-[19px] font-bold tracking-tight">Buy me a coffee</h3>
            <p className="text-[13px] leading-snug text-neutral-500 dark:text-neutral-400">
              PhoneSync is free and local-first. If it saved you time, a coffee
              keeps it going.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close"
            className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-black/[0.05] transition hover:bg-black/[0.1] focus-visible:ring-2 focus-visible:ring-[#0a84ff] dark:bg-white/[0.09]"
          >
            <X size={16} />
          </button>
        </div>

        <div
          className="mt-5 flex rounded-full bg-black/[0.06] p-1 dark:bg-white/[0.09]"
          role="group"
          aria-label="Coffee amount"
        >
          {PRESET_AMOUNTS.map((preset) => (
            <button
              key={preset}
              type="button"
              onClick={() => setSelected(preset)}
              aria-pressed={selected === preset}
              className={`flex-1 rounded-full px-2 py-2 text-[14px] font-semibold whitespace-nowrap transition focus-visible:ring-2 focus-visible:ring-[#0a84ff] ${
                selected === preset
                  ? "bg-white text-neutral-900 shadow dark:bg-neutral-700 dark:text-white"
                  : "text-neutral-500 hover:text-neutral-800 dark:hover:text-white"
              }`}
            >
              ₹{preset}
            </button>
          ))}
          <button
            type="button"
            onClick={() => setSelected("custom")}
            aria-pressed={selected === "custom"}
            className={`flex-1 rounded-full px-2 py-2 text-[14px] font-semibold whitespace-nowrap transition focus-visible:ring-2 focus-visible:ring-[#0a84ff] ${
              selected === "custom"
                ? "bg-white text-neutral-900 shadow dark:bg-neutral-700 dark:text-white"
                : "text-neutral-500 hover:text-neutral-800 dark:hover:text-white"
            }`}
          >
            Custom
          </button>
        </div>

        {selected === "custom" && (
          <label className="mt-3 flex items-center gap-2 rounded-[14px] border border-black/10 bg-white/60 px-3.5 py-2.5 dark:border-white/15 dark:bg-white/[0.07]">
            <span className="text-[15px] font-semibold text-neutral-500">₹</span>
            <input
              type="number"
              inputMode="numeric"
              min="1"
              max="100000"
              step="1"
              value={custom}
              onChange={(e) => setCustom(e.target.value)}
              placeholder="Enter amount"
              aria-label="Custom coffee amount in rupees"
              className="min-w-0 flex-1 bg-transparent text-[15px] font-semibold outline-none placeholder:font-normal placeholder:text-neutral-400"
            />
          </label>
        )}

        <div className="mt-5 flex min-h-[248px] flex-col items-center justify-center">
          {amount === null ? (
            <p className="max-w-[260px] text-[14px] leading-relaxed text-neutral-500 dark:text-neutral-400">
              Enter an amount between ₹1 and ₹1,00,000 and your QR code will
              appear here.
            </p>
          ) : qrState === "error" ? (
            <div className="max-w-[300px]">
              <p role="alert" className="text-[14px] leading-relaxed text-neutral-600 dark:text-neutral-300">
                Couldn’t load the QR code — you may be offline, or the coffee
                service is having a moment. Please try again in a bit.
              </p>
              <a
                href="https://toolsforall.pages.dev"
                target="_blank"
                rel="noreferrer"
                className="mt-3 inline-flex items-center gap-1.5 text-[14px] font-semibold text-[#0a84ff] hover:underline"
              >
                toolsforall.pages.dev <ExternalLink size={14} />
              </a>
            </div>
          ) : (
            <>
              <div className="relative rounded-[24px] bg-white p-3 shadow-[0_16px_44px_rgba(0,0,0,0.18)]">
                {qrState === "loading" && (
                  <div className="absolute inset-0 flex items-center justify-center">
                    <Loader2 size={28} className="animate-spin text-neutral-400" />
                  </div>
                )}
                <img
                  key={amount}
                  src={qrUrl(amount)}
                  alt={`QR code to buy a coffee for ₹${amount}`}
                  className={`h-56 w-56 transition-opacity duration-300 ${qrState === "ready" ? "opacity-100" : "opacity-0"}`}
                  onLoad={() => setQrState("ready")}
                  onError={() => setQrState("error")}
                />
              </div>
              <p className="mt-4 text-[14px] font-semibold">
                Scan with any UPI app · ₹{amount.toLocaleString("en-IN")}
              </p>
              <p className="mt-1 text-[12.5px] text-neutral-500 dark:text-neutral-400">
                Thank you for supporting PhoneSync.
              </p>
            </>
          )}
        </div>
      </div>
    </div>,
    document.body,
  );
}

export function CoffeeButton({ className = "" }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        className={`spring flex items-center justify-center gap-2 rounded-full bg-amber-500/15 px-4 py-2.5 text-[14px] font-semibold text-amber-700 transition hover:bg-amber-500/25 focus-visible:ring-2 focus-visible:ring-amber-500 dark:text-amber-300 ${className}`}
      >
        <Coffee size={16} /> Buy me a coffee
      </button>
      {open && <CoffeeModal onClose={() => setOpen(false)} />}
    </>
  );
}
