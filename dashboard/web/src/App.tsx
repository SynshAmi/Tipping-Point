import { Link, NavLink, Outlet, ScrollRestoration } from "react-router";
import { Logo } from "./Logo";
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
          {/* Named here, because some screen readers spell out CSS capitals. */}
          <Link className="nav-brand" to="/" aria-label="Tipping point">
            <Logo />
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
            <li>
              <NavLink to="/use-it">Use it</NavLink>
            </li>
          </ul>
          <ThemeToggle />
        </nav>
      </header>
      <main id="main" tabIndex={-1}>
        <Outlet />
      </main>
      <ScrollRestoration />
    </>
  );
}
