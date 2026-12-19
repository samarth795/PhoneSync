import { useRef, useState } from "react";
import { ChevronDown, RotateCcw } from "lucide-react";
import {
  DEFAULT_TEMPLATE,
  TEMPLATE_TOKENS,
  renderTemplate,
  saveTemplate,
} from "../lib.js";

/** Collapsible glass section — keeps advanced options out of the way. */
export function Collapsible({ title, hint, defaultOpen = false, children }) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <div className="rounded-[18px] bg-black/[0.035] dark:bg-white/[0.05]">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        className="flex w-full items-center gap-2 rounded-[18px] px-4 py-3 text-left focus-visible:ring-2 focus-visible:ring-[#0a84ff]"
      >
        <span className="flex-1">
          <span className="block text-[14px] font-semibold">{title}</span>
          {hint && (
            <span className="block text-[12.5px] text-neutral-500 dark:text-neutral-400">
              {hint}
            </span>
          )}
        </span>
        <ChevronDown
          size={17}
          className={`shrink-0 text-neutral-400 transition-transform duration-200 ${open ? "rotate-180" : ""}`}
        />
      </button>
      {open && <div className="rise-in px-4 pb-4">{children}</div>}
    </div>
  );
}

/**
 * Filename template field with token chips and a live preview.
 * Persists to localStorage so Save and Wi-Fi share the same template.
 */
export function TemplateField({ value, onChange, disabled = false, id = "filename-template" }) {
  const inputRef = useRef(null);

  const update = (next) => {
    onChange(next);
    saveTemplate(next);
  };

  const insertToken = (token) => {
    const input = inputRef.current;
    if (!input || disabled) return;
    const start = input.selectionStart ?? value.length;
    const end = input.selectionEnd ?? value.length;
    const next = value.slice(0, start) + token + value.slice(end);
    update(next);
    requestAnimationFrame(() => {
      input.focus();
      const caret = start + token.length;
      input.setSelectionRange(caret, caret);
    });
  };

  const preview = renderTemplate(value);
  const isDefault = !value.trim() || value.trim() === DEFAULT_TEMPLATE;

  return (
    <div className={disabled ? "opacity-60" : ""}>
      <label htmlFor={id} className="mb-1.5 block text-[13px] font-semibold">
        Filename template
      </label>
      <div className="flex gap-2">
        <input
          ref={inputRef}
          id={id}
          value={value}
          disabled={disabled}
          onChange={(e) => update(e.target.value)}
          placeholder={DEFAULT_TEMPLATE}
          spellCheck={false}
          autoComplete="off"
          className="min-w-0 flex-1 rounded-[12px] bg-black/[0.05] px-3.5 py-2.5 font-mono text-[13.5px] outline-none focus:ring-2 focus:ring-[#0a84ff]/60 disabled:cursor-not-allowed dark:bg-white/[0.08]"
        />
        {!isDefault && !disabled && (
          <button
            type="button"
            onClick={() => update(DEFAULT_TEMPLATE)}
            title="Reset to original names"
            aria-label="Reset filename template"
            className="flex shrink-0 items-center gap-1.5 rounded-[12px] bg-black/[0.05] px-3 py-2.5 text-[13px] font-semibold transition hover:bg-black/[0.09] focus-visible:ring-2 focus-visible:ring-[#0a84ff] dark:bg-white/[0.09]"
          >
            <RotateCcw size={14} /> Reset
          </button>
        )}
      </div>
      <div className="mt-2 flex flex-wrap gap-1.5" aria-label="Insert a token">
        {TEMPLATE_TOKENS.map(([token, label]) => (
          <button
            key={token}
            type="button"
            disabled={disabled}
            onClick={() => insertToken(token)}
            title={`${label} — tap to insert`}
            className="glass-chip rounded-full px-2.5 py-1 font-mono text-[12px] font-semibold text-[#0a84ff] disabled:cursor-not-allowed"
          >
            {token}
            <span className="ml-1.5 font-sans font-medium text-neutral-500 dark:text-neutral-400">
              {label}
            </span>
          </button>
        ))}
      </div>
      <p className="mt-2 text-[12.5px] text-neutral-500 tabular-nums dark:text-neutral-400" aria-live="polite">
        Preview: <span className="font-mono font-medium">IMG_1234.HEIC</span>
        {" → "}
        <span className="font-mono font-semibold text-neutral-700 dark:text-neutral-200">
          {preview}.HEIC
        </span>
      </p>
    </div>
  );
}
