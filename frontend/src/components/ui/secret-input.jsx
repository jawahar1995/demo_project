import React, { useEffect, useRef, useState, forwardRef } from "react";
import { Eye, EyeOff } from "lucide-react";
import { Input } from "./input";

// Password/secret input with a reveal toggle.
// Behaviour:
//   - Masked by default (same as type="password")
//   - Eye icon flips to plaintext for REVEAL_TIMEOUT_MS seconds, then auto-hides
//   - Re-clicking resets the timer
//   - Pressing Tab or blurring the input immediately re-hides (shoulder-surf
//     protection — don't leave plaintext on screen if the user walks away)
//   - Accepts all the same props as <Input> so it's a drop-in replacement
//     anywhere we used `type="password"` before
const REVEAL_TIMEOUT_MS = 10_000;

export const SecretInput = forwardRef(function SecretInput(
  { className = "", onBlur, onReveal, testIdPrefix = "secret-input", ...rest },
  ref,
) {
  const [revealed, setRevealed] = useState(false);
  const timerRef = useRef(null);

  const startAutoHide = () => {
    if (timerRef.current) clearTimeout(timerRef.current);
    timerRef.current = setTimeout(() => setRevealed(false), REVEAL_TIMEOUT_MS);
  };

  const toggle = (e) => {
    e.preventDefault();
    setRevealed((prev) => {
      const next = !prev;
      if (next) {
        startAutoHide();
        if (onReveal) onReveal();
      } else if (timerRef.current) {
        clearTimeout(timerRef.current);
        timerRef.current = null;
      }
      return next;
    });
  };


  useEffect(
    () => () => {
      if (timerRef.current) clearTimeout(timerRef.current);
    },
    [],
  );

  const handleBlur = (e) => {
    // Re-hide the moment focus leaves the field — prevents leaving plaintext
    // on screen if the user walks away from their desk.
    if (revealed) setRevealed(false);
    onBlur?.(e);
  };

  return (
    <div className={`relative ${className}`}>
      <Input
        ref={ref}
        type={revealed ? "text" : "password"}
        onBlur={handleBlur}
        className="pr-10"
        data-testid={`${testIdPrefix}-field`}
        {...rest}
      />
      <button
        type="button"
        onClick={toggle}
        tabIndex={-1}
        aria-label={revealed ? "Hide secret" : "Reveal secret for 10 seconds"}
        title={revealed ? "Hide secret" : "Reveal for 10 seconds"}
        className="absolute right-1 top-1/2 -translate-y-1/2 h-8 w-8 flex items-center justify-center text-gray-500 hover:text-gray-900 hover:bg-gray-100 transition-colors"
        data-testid={`${testIdPrefix}-toggle`}
      >
        {revealed ? <EyeOff size={14} /> : <Eye size={14} />}
      </button>
    </div>
  );
});
