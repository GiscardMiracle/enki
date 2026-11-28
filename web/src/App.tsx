import { Link, Navigate, Route, Routes } from "react-router-dom";
import Shell from "./components/Shell";
import { Empty, Spinner } from "./components/ui";
import { useAuth } from "./lib/auth";
import Account from "./pages/Account";
import Forgot from "./pages/Forgot";
import Login from "./pages/Login";
import Pending from "./pages/Pending";
import SetPassword from "./pages/SetPassword";
import AssignmentDetail from "./pages/staff/AssignmentDetail";
import Assignments from "./pages/staff/Assignments";
import Exams, { ExamBoard } from "./pages/staff/Exams";
import Groups from "./pages/staff/Groups";
import Integrations from "./pages/staff/Integrations";
import Overview from "./pages/staff/Overview";
import Users from "./pages/staff/Users";
import AssignmentView from "./pages/student/AssignmentView";
import ExamRoom from "./pages/student/ExamRoom";
import StudentHome from "./pages/student/Home";

function NotFound() {
  return (
    <div className="page">
      <div className="card" style={{ marginTop: 40 }}>
        <Empty title="This tablet does not exist" action={<Link className="btn" to="/">Back home</Link>}>
          The page you are looking for was never written, or has been moved.
        </Empty>
      </div>
    </div>
  );
}

/** One URL space for everyone: what a route shows depends on the signed-in role. */
export default function App() {
  const { me, loading, can } = useAuth();

  if (loading) {
    return <div style={{ minHeight: "100vh", display: "grid", placeItems: "center" }}><Spinner /></div>;
  }

  if (!me) {
    return (
      <Routes>
        <Route path="/set-password" element={<SetPassword />} />
        <Route path="/forgot" element={<Forgot />} />
        <Route path="*" element={<Login />} />
      </Routes>
    );
  }

  if (me.role === "pending") {
    return (
      <Routes>
        <Route path="/set-password" element={<SetPassword />} />
        <Route path="*" element={<Pending />} />
      </Routes>
    );
  }

  const staff = me.role === "owner" || me.role === "staff";
  return (
    <Routes>
      <Route path="/set-password" element={<SetPassword />} />
      <Route path="/forgot" element={<Navigate to="/" replace />} />
      <Route element={<Shell />}>
        <Route index element={staff ? <Overview /> : <StudentHome />} />
        <Route path="account" element={<Account />} />
        {staff && can("users.manage") && <Route path="users" element={<Users />} />}
        {staff && <Route path="groups" element={<Groups />} />}
        {staff && <Route path="assignments" element={<Assignments />} />}
        {staff && <Route path="assignments/:id" element={<AssignmentDetail />} />}
        {staff && can("integrations.manage") && <Route path="integrations" element={<Integrations />} />}
        {staff && <Route path="exams" element={<Exams />} />}
        {staff && <Route path="exams/:id" element={<ExamBoard />} />}
        {!staff && <Route path="assignments/:slug" element={<AssignmentView />} />}
        {!staff && <Route path="exams/:id" element={<ExamRoom />} />}
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  );
}
