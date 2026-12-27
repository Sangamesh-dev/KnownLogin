/** What is true for the browser demo. The full app has its own page: ../pages/Privacy.tsx. */
export function Privacy() {
  return (
    <div className="privacy">
      <p className="lead">
        This demo runs in your browser and sends nothing that you do here to anyone. There are no accounts, no cookies, no
        analytics and no ads.
      </p>
      <section>
        <h2>What your browser keeps</h2>
        <ul className="plain">
          <li>If you choose light or dark mode, your browser remembers that one word under the name “knownlogin-theme”.</li>
          <li>The invented logins, your verdicts and your notes are only in the memory of this page. A reload clears them.</li>
        </ul>
      </section>
      <section>
        <h2>Who can see your visit</h2>
        <p>
          GitHub hosts these pages. Like every web host it can see your IP address, and it may log it for security. That is
          covered by the{" "}
          <a href="https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement">
            GitHub privacy statement
          </a>
          . We get no visitor data from GitHub Pages.
        </p>
      </section>
      <section>
        <h2>The full app is different</h2>
        <p>
          The full app has accounts, cookies and a database, and its own privacy page explains them. You can read it in the{" "}
          <a href="https://github.com/Sangamesh-dev/KnownLogin/blob/main/docs/privacy.md">documents on GitHub</a>.
        </p>
      </section>
    </div>
  );
}
