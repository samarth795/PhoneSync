import { useEffect, useState } from "react";
import { reverse, tell } from "../actions";
export default function Notices() {
  const [message, set] = useState(null);
  useEffect(() => {
    const receive = (e) => set(e.detail);
    window.addEventListener("phonesync-notice", receive);
    return () => window.removeEventListener("phonesync-notice", receive);
  }, []);
  useEffect(() => {
    if (!message) return;
    const timer = setTimeout(
      () => set(null),
      Math.max(0, message.expires - Date.now()),
    );
    return () => clearTimeout(timer);
  }, [message]);
  return (
    <div role="status" aria-live="polite" className="notices">
      {message && (
        <div className="row">
          {message.text}
          {message.undo && (
            <button
              onClick={async () => {
                try {
                  await reverse(message);
                  tell("Change undone");
                } catch (e) {
                  tell(e.message);
                }
              }}
            >
              Undo
            </button>
          )}
          <button aria-label="Dismiss notification" onClick={() => set(null)}>
            ×
          </button>
        </div>
      )}
    </div>
  );
}
