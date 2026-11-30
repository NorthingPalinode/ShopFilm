import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { lazy, StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { HashRouter, Route, Routes } from "react-router-dom";
import { Toaster } from "./components/ui";
import AppShell from "./components/AppShell";
import Create from "./pages/Create";
import Home from "./pages/Home";
import Library from "./pages/Library";
import Shop from "./pages/Shop";
import TemplateDetail from "./pages/TemplateDetail";
import Works from "./pages/Works";
import "./index.css";

const Production = lazy(() => import("./pages/Production"));
const Workspace = lazy(() => import("./pages/Workspace"));

const qc = new QueryClient({ defaultOptions: { queries: { refetchOnWindowFocus: false, retry: 1 } } });

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={qc}>
      <HashRouter>
        <Routes>
          <Route element={<AppShell />}>
            <Route path="/" element={<Home />} />
            <Route path="/create" element={<Create />} />
            <Route path="/library" element={<Library />} />
            <Route path="/works" element={<Works />} />
            <Route path="/shop" element={<Shop />} />
            <Route path="/templates/:id" element={<TemplateDetail />} />
            <Route path="/p/:id" element={<Workspace />} />
            <Route path="/film/:id" element={<Production />} />
          </Route>
        </Routes>
      </HashRouter>
      <Toaster />
    </QueryClientProvider>
  </StrictMode>,
);
