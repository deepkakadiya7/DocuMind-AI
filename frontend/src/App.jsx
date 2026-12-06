import { lazy, Suspense } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import { auth } from "./lib/api";
import Layout from "./components/Layout";
import Login from "./pages/Login";
import { Spinner } from "./components/ui";
const Dashboard = lazy(() => import("./pages/Dashboard"));
const Cases = lazy(() => import("./pages/Cases"));
const CaseDetail = lazy(() => import("./pages/CaseDetail"));
const DocumentDetail = lazy(() => import("./pages/DocumentDetail"));
const Ask = lazy(() => import("./pages/Ask"));
const Search = lazy(() => import("./pages/Search"));
const Playground = lazy(() => import("./pages/Playground"));
const Admin = lazy(() => import("./pages/Admin"));
const Integrations = lazy(() => import("./pages/Integrations"));

function Protected({ children, admin }) {
  if (!auth.token) return <Navigate to="/login" replace />;
  if (admin && auth.user?.role !== "admin") return <Navigate to="/" replace />;
  return children;
}

export default function App() {
  return (
    <Suspense fallback={<Spinner />}>
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route element={<Protected><Layout /></Protected>}>
        <Route index element={<Dashboard />} />
        <Route path="cases" element={<Cases />} />
        <Route path="cases/:id" element={<CaseDetail />} />
        <Route path="documents/:id" element={<DocumentDetail />} />
        <Route path="ask" element={<Ask />} />
        <Route path="search" element={<Search />} />
        <Route path="playground" element={<Playground />} />
        <Route path="integrations" element={<Integrations />} />
        <Route path="admin" element={<Protected admin><Admin /></Protected>} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
    </Suspense>
  );
}
