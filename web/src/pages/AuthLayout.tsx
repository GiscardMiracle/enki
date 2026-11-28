import type { ReactNode } from "react";
import { GlyphRain, MedallionRings } from "../components/Ornaments";

/** Split screen: the living emblem on the left, the form on the right. */
export default function AuthLayout({ children }: { children: ReactNode }) {
  return (
    <div className="auth">
      <section className="auth-hero" aria-hidden="true">
        <GlyphRain />
        <div className="hero-inner">
          <div className="medallion">
            <MedallionRings />
            <img src="/medallion.webp" alt="" />
          </div>
          <div className="wordmark gold-text">ENKI</div>
          <div className="divider-star" style={{ width: "min(420px, 80%)" }}>✦</div>
          <div className="tagline">Where Knowledge Becomes Skill</div>
        </div>
      </section>
      <section className="auth-panel">
        <div className="auth-card">
          <div className="auth-mobile-brand">
            <div className="brand-medal" style={{ width: 54, height: 54 }}><img src="/medallion.webp" alt="" /></div>
            <div>
              <div className="brand-name gold-text" style={{ fontSize: 26 }}>ENKI</div>
              <div className="brand-sub">Where knowledge becomes skill</div>
            </div>
          </div>
          {children}
        </div>
      </section>
    </div>
  );
}
