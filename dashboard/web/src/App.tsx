import { Link, NavLink, Outlet } from "react-router";
import { ThemeToggle } from "./ThemeToggle";
import "./shell.css";

export function App() {
  return (
    <>
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      <header className="nav">
        <nav className="nav-inner" aria-label="Main">
          <Link className="nav-brand" to="/">
            Tipping point
          </Link>
          <ul className="nav-links">
            <li>
              <NavLink to="/">Lab</NavLink>
            </li>
            <li>
              <NavLink to="/findings">Findings</NavLink>
            </li>
            <li>
              <NavLink to="/how-it-works">How it works</NavLink>
            </li>
          </ul>
          <ThemeToggle />
        </nav>
      </header>
      <main id="main" tabIndex={-1}>
        <Outlet />
      </main>
    </>
  );
}
