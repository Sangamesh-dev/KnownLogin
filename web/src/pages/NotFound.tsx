import { Link } from "../router";

export function NotFound({ demo }: { demo: boolean }) {
  return (
    <section className="panel not-found">
      <p className="mono" aria-hidden="true">
        404
      </p>
      <p>We do not know this address. The link may be old, or it has a typing mistake.</p>
      <Link href="/" className="button main">
        {demo ? "Try a login" : "Go to the start page"}
      </Link>
    </section>
  );
}
