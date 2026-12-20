import { Empty, Spinner } from "../../components/ui";
import { nowSec, useStudent } from "../../lib/student";
import type { MyDefense } from "../../lib/types";
import { DefenseCard } from "./Results";

export default function MyDefenses() {
  const { defenses } = useStudent();
  const now = nowSec();
  const upcoming = defenses?.filter((d) => d.starts_at + d.minutes * 60 > now) ?? [];
  const past = defenses?.filter((d) => d.starts_at + d.minutes * 60 <= now).reverse() ?? [];
  const sections: [string, MyDefense[]][] = [["Upcoming", upcoming], ["Past", past]];

  return (
    <div className="page">
      <div className="page-head">
        <div className="grow">
          <div className="eyebrow">Work</div>
          <h1>Defenses</h1>
          <p>Your time slot to present your work to an evaluator. Be there a few minutes early, with your repository ready to show.</p>
        </div>
      </div>
      {!defenses ? <div className="empty"><Spinner /></div> : !defenses.length ? (
        <div className="card"><Empty title="No defense scheduled">When a defense is planned for one of your assignments, your slot appears here.</Empty></div>
      ) : (
        <div className="stack" style={{ gap: 32 }}>
          {sections.filter(([, list]) => list.length).map(([title, list]) => (
            <section key={title}>
              <h2 style={{ fontSize: 18, marginBottom: 14 }}>{title}</h2>
              <div className="a-grid">{list.map((d) => <DefenseCard key={d.slug} d={d} />)}</div>
            </section>
          ))}
        </div>
      )}
    </div>
  );
}
