import React, { useEffect, useState } from "react";
import { api } from "../lib/api";
import { Smartphone } from "lucide-react";

export default function DevicePicker({ value, onChange, className }) {
  const [devices, setDevices] = useState([]);

  useEffect(() => {
    api.listDevices().then((r) => setDevices(r.devices || [])).catch(() => {});
  }, []);

  return (
    <select
      value={value}
      onChange={(e) => onChange(e.target.value)}
      className={`h-7 text-xs border border-gray-300 dark:border-gray-600 bg-white dark:bg-gray-700 dark:text-gray-100 ${className || ""}`}
      data-testid="inspector-case-device"
    >
      <option value="">Desktop Chrome (default)</option>
      {devices.map((d) => (
        <option key={d} value={d}>{d}</option>
      ))}
    </select>
  );
}
