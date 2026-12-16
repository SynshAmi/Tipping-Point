import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { createBrowserRouter, RouterProvider } from "react-router";
import { App } from "./App";
import { EmptyPage } from "./EmptyPage";
import { loadFindings } from "./findings/data";
import { Findings, FindingsError } from "./findings/Findings";
import { HowItWorks } from "./how-it-works/HowItWorks";
import { Lab } from "./lab/Lab";
import "./tokens.css";
import "./base.css";

const router = createBrowserRouter([
  {
    element: <App />,
    children: [
      { index: true, element: <Lab /> },
      {
        path: "findings",
        element: <Findings />,
        loader: loadFindings,
        hydrateFallbackElement: <EmptyPage title="Findings" />,
        errorElement: <FindingsError />,
      },
      { path: "how-it-works", element: <HowItWorks /> },
      { path: "*", element: <EmptyPage title="Page not found" /> },
    ],
  },
]);

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <RouterProvider router={router} />
  </StrictMode>,
);
