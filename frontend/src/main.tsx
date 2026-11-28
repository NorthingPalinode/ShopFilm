import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { HashRouter, Route, Routes } from "react-router-dom";
import { Toaster } from "./components/ui";
import AppShell from "./components/AppShell";
import Home from "./pages/Home";
import Production from "./pages/Production";
import Shop from "./pages/Shop";
import TemplateDetail from "./pages/TemplateDetail";
import Works from "./pages/Works";
import Workspace from "./pages/Workspace";
import "./index.css";

const qc = new QueryClient({ defaultOptions: { queries: { refetchOnWindowFocus: false, retry: 1 } } });

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={qc}>
      <HashRouter>
        <Routes>
          <Route element={<AppShell />}>
            <Route path="/" element={<Home />} />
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
