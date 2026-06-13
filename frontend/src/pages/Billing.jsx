import React, { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { api } from "../lib/api";
import SubscriptionPanel from "../components/SubscriptionPanel";

const TOAST_KEYS = {
  success: "gl_billing_success_toast",
  canceled: "gl_billing_canceled_toast",
};

export default function Billing() {
  const [searchParams, setSearchParams] = useSearchParams();
  const handledRef = useRef(false);
  const [panelKey, setPanelKey] = useState(0);

  useEffect(() => {
    if (handledRef.current) return;
    const success = searchParams.get("success") === "1";
    const canceled = searchParams.get("canceled") === "1";
    const sessionId = searchParams.get("session_id");
    if (!success && !canceled) return;

    handledRef.current = true;

    const finish = () => {
      const next = new URLSearchParams(searchParams);
      next.delete("success");
      next.delete("canceled");
      next.delete("session_id");
      setSearchParams(next, { replace: true });
      setPanelKey((k) => k + 1);
    };

    (async () => {
      if (success && sessionId) {
        try {
          await api.confirmBillingSession(sessionId);
        } catch (e) {
          const msg = e?.response?.data?.detail || e?.message;
          toast.error(
            typeof msg === "string"
              ? msg
              : "Could not confirm subscription — try refreshing or contact support.",
          );
          finish();
          return;
        }
      }

      if (success && !sessionStorage.getItem(TOAST_KEYS.success)) {
        sessionStorage.setItem(TOAST_KEYS.success, "1");
        toast.success("Greenlight PRO is active — thank you!");
        setTimeout(() => sessionStorage.removeItem(TOAST_KEYS.success), 15000);
      }
      if (canceled && !sessionStorage.getItem(TOAST_KEYS.canceled)) {
        sessionStorage.setItem(TOAST_KEYS.canceled, "1");
        toast.message("Checkout canceled — no charge.");
        setTimeout(() => sessionStorage.removeItem(TOAST_KEYS.canceled), 15000);
      }
      finish();
    })();
  }, [searchParams, setSearchParams]);

  return (
    <div className="px-4 sm:px-6 lg:px-8 py-6 sm:py-8 max-w-[900px] mx-auto">
      <SubscriptionPanel key={panelKey} />
    </div>
  );
}