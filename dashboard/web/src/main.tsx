import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { createBrowserRouter, RouterProvider } from "react-router";
import { App } from "./App";
import { EmptyPage } from "./EmptyPage";
import { Lab } from "./lab/Lab";
import "./tokens.css";
import "./base.css";

const router = createBrowserRouter([
  {
    element: <App />,
    children: [
      { index: true, element: <Lab /> },
      { path: "findings", element: <EmptyPage title="Findings" /> },
      { path: "how-it-works", element: <EmptyPage title="How it works" /> },
      { path: "*", element: <EmptyPage title="Page not found" /> },
    ],
  },
]);

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <RouterProvider router={router} />
  </StrictMode>,
);
