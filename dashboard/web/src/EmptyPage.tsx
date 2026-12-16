/** Stand-in until each page is built; names the page for browsers and screen readers. */
export function EmptyPage({ title }: { title: string }) {
  return (
    <>
      <title>{`${title} · Tipping point`}</title>
      <h1 className="visually-hidden">{title}</h1>
    </>
  );
}
