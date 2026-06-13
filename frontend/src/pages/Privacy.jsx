import React from "react";

export default function Privacy() {
  return (
    <div className="max-w-3xl mx-auto py-10 px-6">
      <header className="mb-8">
        <h1 className="text-3xl font-semibold tracking-tight text-slate-900">
          Privacy policy
        </h1>
        <p className="text-sm text-slate-500 mt-2">
          Greenlight Recorder — Chrome extension &amp; Greenlight web app.{" "}
          <span className="font-mono text-xs">v0.1.0 · last updated 2026-05-08</span>
        </p>
      </header>

      <article className="space-y-6 text-slate-700 text-[15px] leading-relaxed">
        <section>
          <h2 className="text-lg font-semibold text-slate-900 mb-2">
            What the extension records
          </h2>
          <p>
            When you click <strong>Start recording</strong> in the Greenlight
            Recorder popup, the extension captures the following events from
            the active browser tab and the tabs you navigate to during the
            session:
          </p>
          <ul className="list-disc pl-6 mt-2 space-y-1">
            <li>Clicks (with the visible text and an accessible selector for the target).</li>
            <li>Form input values, except for password fields (see below).</li>
            <li>Form submissions, dropdown changes, checkbox / radio toggles.</li>
            <li>Page navigations (URLs).</li>
            <li>Assertions you add via the right-click menu (“Assert text contains…”, “Assert URL contains…”, “Assert visible”).</li>
          </ul>
          <p className="mt-3">
            The extension does <strong>not</strong> record at any other time. It
            does not run analytics. It does not capture screenshots, video,
            cookies, or local storage.
          </p>
        </section>

        <section>
          <h2 className="text-lg font-semibold text-slate-900 mb-2">
            Password masking
          </h2>
          <p>
            Inputs whose <code className="px-1 bg-slate-100 rounded">type</code>{" "}
            is <code className="px-1 bg-slate-100 rounded">password</code>, or
            whose <code className="px-1 bg-slate-100 rounded">name</code> /{" "}
            <code className="px-1 bg-slate-100 rounded">id</code> /{" "}
            <code className="px-1 bg-slate-100 rounded">autocomplete</code>{" "}
            attribute matches{" "}
            <code className="px-1 bg-slate-100 rounded">/password|passwd|pwd|secret/i</code>,
            are replaced with the literal string{" "}
            <code className="px-1 bg-slate-100 rounded">&quot;&lt;masked&gt;&quot;</code>{" "}
            <em>before</em> the event leaves your browser. The plaintext
            password is never sent over the network. As a defence in depth,
            the Greenlight backend re-applies the same masking on receipt
            before any data is persisted.
          </p>
        </section>

        <section>
          <h2 className="text-lg font-semibold text-slate-900 mb-2">
            Where the data goes
          </h2>
          <p>
            Recorded events are sent to the Greenlight URL you configure in
            the popup, under its <code className="px-1 bg-slate-100 rounded">/api</code>{" "}
            routes, authenticated with the 24-hour extension
            token you paste from{" "}
            <code className="px-1 bg-slate-100 rounded">/extension-auth</code>.
            Greenlight is self-hosted: each deployment retains full control of
            its own data, and recordings are stored only in the MongoDB
            instance configured by the operator running that backend.
          </p>
          <p className="mt-3">
            Greenlight does not share your recordings or test data with any
            third party.
          </p>
        </section>

        <section>
          <h2 className="text-lg font-semibold text-slate-900 mb-2">
            Retention
          </h2>
          <ul className="list-disc pl-6 space-y-1">
            <li>
              <strong>Unfinalized recordings</strong> (you started recording
              but never clicked &quot;Stop &amp; save&quot;): auto-deleted by
              MongoDB TTL <strong>7 days</strong> after creation.
            </li>
            <li>
              <strong>Finalized recordings</strong> (saved as test cases):
              retained for as long as the parent project exists, so the
              recording is auditable next to its derived test case.
            </li>
            <li>
              <strong>Test execution artifacts</strong> (videos, traces,
              screenshots): retained per the Greenlight project&#39;s
              configured retention. Default 30 days for live event streams.
            </li>
          </ul>
        </section>

        <section>
          <h2 className="text-lg font-semibold text-slate-900 mb-2">
            Permissions used
          </h2>
          <ul className="list-disc pl-6 space-y-1">
            <li><code className="px-1 bg-slate-100 rounded">storage</code> — store the Greenlight URL + extension token between popup opens.</li>
            <li><code className="px-1 bg-slate-100 rounded">activeTab</code>, <code className="px-1 bg-slate-100 rounded">tabs</code> — send messages to the active tab so context-menu assertions reach the page.</li>
            <li><code className="px-1 bg-slate-100 rounded">contextMenus</code> — add the &quot;Greenlight: Assert…&quot; entries to the right-click menu.</li>
            <li><code className="px-1 bg-slate-100 rounded">scripting</code> — reserved for the upcoming inline-replay preview (Phase F-3); not currently invoked.</li>
            <li><code className="px-1 bg-slate-100 rounded">host_permissions: &lt;all_urls&gt;</code> — the recorder must work on every site you test. Data is only captured while a recording is active.</li>
          </ul>
        </section>

        <section>
          <h2 className="text-lg font-semibold text-slate-900 mb-2">
            Contact
          </h2>
          <p>
            Questions or removal requests:{" "}
            <a
              href="mailto:privacy@makerbay.xyz"
              className="text-emerald-700 hover:underline"
            >
              privacy@makerbay.xyz
            </a>
            .
          </p>
        </section>
      </article>
    </div>
  );
}
