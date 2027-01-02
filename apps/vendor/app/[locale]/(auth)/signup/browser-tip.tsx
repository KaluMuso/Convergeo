"use client";

import { useEffect, useState } from "react";

export function BrowserTip({ title, help }: { title: string; help: string }) {
  const [embedded, setEmbedded] = useState(false);
  useEffect(() => {
    setEmbedded(/WhatsApp|FBAN|FBAV|FB_IAB|FBIOS|FB4A/i.test(navigator.userAgent));
  }, []);
  if (!embedded) return null;
  return (
    <aside className="mb-4 rounded bg-primary/10 p-3 text-sm text-text">
      <strong className="block">{title}</strong>
      {help}
    </aside>
  );
}
