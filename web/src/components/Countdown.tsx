import { useEffect, useState } from "react";
import { span } from "../lib/format";

/** Live badge: "due in 2d 4h" (amber in the last 24 h), "closed 3h ago". */
export function Countdown({ due, locked }: { due: number; locked?: boolean }) {
  const [now, setNow] = useState(() => Date.now() / 1000);
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now() / 1000), 30_000);
    return () => clearInterval(t);
  }, []);
  const left = due - now;
  if (left <= 0 || locked) return <span className="badge badge-ko badge-dot">closed {left <= 0 ? `${span(left)} ago` : ""}</span>;
  return <span className={`badge badge-dot ${left < 86400 ? "badge-warn" : "badge-lapis"}`}>due in {span(left)}</span>;
}
