import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { Icon, type IconName } from "../../components/Icon";

const SECTIONS: { id: string; icon: IconName; title: string; body: ReactNode }[] = [
  {
    id: "github", icon: "github", title: "Your GitHub account",
    body: (
      <>
        <p>Every assignment is handed in through a private GitHub repository created for you. ENKI needs your GitHub
          username to create it: check it on your <Link to="/account">account page</Link>, and send it to the ENKI team if it is missing.</p>
        <p>To clone and push, add an SSH key to GitHub once:</p>
        <pre><code>{`ssh-keygen -t ed25519 -C "you@example.com"
cat ~/.ssh/id_ed25519.pub   # paste it in GitHub → Settings → SSH and GPG keys
ssh -T git@github.com       # "Hi <username>!" means it works`}</code></pre>
      </>
    ),
  },
  {
    id: "assignments", icon: "scroll", title: "Assignments",
    body: (
      <>
        <ol>
          <li><b>Accept the invitation.</b> When an assignment opens, GitHub invites you to your repository. The assignment page
            has a button that opens the invitation.</li>
          <li><b>Clone it</b> with the command shown on the assignment page.</li>
          <li><b>Push before the deadline.</b> Only what is pushed counts. Most assignments make the repository read-only at the
            deadline: after it, you can no longer push.</li>
        </ol>
        <pre><code>{`git add my_file.c
git commit -m "Add my_strlen"
git push`}</code></pre>
        <p>Read the subject to the end: file names, function prototypes and forbidden functions are checked by the tests.</p>
      </>
    ),
  },
  {
    id: "results", icon: "chart", title: "Test results",
    body: (
      <>
        <p>Your repository is tested automatically. Each run shared with you appears on the assignment page and on the{" "}
          <Link to="/results">Results</Link> page:</p>
        <ul>
          <li><b>Score</b>: passed tests out of the total.</li>
          <li><b>Failed tests</b>, grouped by exercise: open the run to see them.</li>
          <li><b>Coding style</b>: major · minor · info faults found in your code.</li>
          <li><b>Full output</b>, when available: exactly what the tests printed, to understand a failure.</li>
        </ul>
        <p>A crash, a timeout or a memory leak makes a test fail: test your code with your own <code>main</code> and with{" "}
          <code>valgrind</code> before pushing.</p>
      </>
    ),
  },
  {
    id: "exams", icon: "hourglass", title: "Live exams",
    body: (
      <>
        <p>An exam has an opening window. You can start it any time inside that window; once started, the clock runs for the
          exam's full length (and stops at the end of the window at the latest).</p>
        <ul>
          <li>The subject appears only once you start.</li>
          <li>The room runs in full screen. Leaving it, switching tab or pasting text is recorded and shown to the proctors.</li>
          <li>Your files are saved every 5 seconds and submitted automatically when time is up.</li>
          <li>When the exam allows it, the <b>Run</b> button compiles your files and runs the program, with valgrind if you tick it.
            Add a <code>main.c</code> to test your functions.</li>
        </ul>
      </>
    ),
  },
  {
    id: "defenses", icon: "podium", title: "Defenses",
    body: (
      <>
        <p>For some assignments you present your work to an evaluator. Your slot (day, time, length and place) appears on the{" "}
          <Link to="/defenses">Defenses</Link> page and in your <Link to="/planning">planning</Link>, and you receive an email if it changes.</p>
        <p>Be there a few minutes early with your repository ready to show. Your grade and the evaluator's feedback appear once the
          ENKI team publishes them. Missing your slot is marked as absent.</p>
      </>
    ),
  },
  {
    id: "help", icon: "info", title: "Something is wrong?",
    body: (
      <ul>
        <li><b>“Repository coming”</b> for a long time, or <b>“being fixed by staff”</b>: the ENKI team sees it on their side; tell them if it lasts.</li>
        <li><b>No invitation</b>: check the email of your GitHub account, or open the assignment page and use the invitation button.</li>
        <li><b>A test result you do not understand</b>: open the full output first, then ask the ENKI team.</li>
      </ul>
    ),
  },
];

export default function Guide() {
  return (
    <div className="page">
      <div className="page-head">
        <div className="grow">
          <div className="eyebrow">Help</div>
          <h1>Guide</h1>
          <p>How ENKI works, from your first repository to your defense.</p>
        </div>
      </div>
      <div className="guide-grid">
        <nav className="guide-toc" aria-label="On this page">
          {SECTIONS.map((s) => <a key={s.id} href={`#${s.id}`}>{s.title}</a>)}
        </nav>
        <div className="stack" style={{ gap: 20 }}>
          {SECTIONS.map((s) => (
            <section key={s.id} id={s.id} className="card card-pad guide-section">
              <h2><span className="panel-icon"><Icon name={s.icon} size={15} /></span>{s.title}</h2>
              <div className="prose">{s.body}</div>
            </section>
          ))}
        </div>
      </div>
    </div>
  );
}
