// Panel of Dev Turnout for Git. Plain JavaScript: there is no build step.
//
// Names, commit messages and refs come from the repositories. They are only
// ever inserted as text, never as HTML.

const DOMAIN = "dev_turnout";
const BRANCH = "refs/heads/";
const TAG = "refs/tags/";
const COMMIT = "commit";

const TEXTS = {
  en: {
    menu: "Open menu",
    add: "Add repository",
    refresh: "Look for new commits",
    empty: "No repositories yet",
    emptyHint:
      "Add the Git repository of your custom integration to install any branch, tag or commit of it.",
    url: "Repository URL",
    urlHint: "HTTP or HTTPS address, as used for git clone.",
    token: "Access token",
    tokenHint: "Only needed for private repositories. Read access is enough.",
    state: "State",
    branches: "Branches",
    tags: "Tags",
    commit: "Commit",
    commitOther: "Other commit…",
    sha: "Full SHA of the commit",
    path: "Path in the repository",
    pathHint:
      "Folder that contains manifest.json. Leave empty to search custom_components. A single dot is the root of the repository.",
    integration: "Integration",
    several: "The repository contains several integrations. Choose one.",
    replaceHint:
      "An existing folder of the integration in custom_components is replaced and kept as a backup.",
    next: "Next",
    back: "Back",
    cancel: "Cancel",
    install: "Install",
    reading: "Reading the repository…",
    installing: "Installing…",
    checking: "Looking for new commits…",
    installed: "Installed: {sha}",
    notInstalled: "Not installed",
    upToDate: "Up to date",
    pinned: "Fixed state, no updates",
    gone: "The branch no longer exists on the server.",
    updates: "New commits",
    otherCommit: "The branch now points to {sha}.",
    more: "and more",
    update: "Update",
    private: "with token",
    remove: "Remove…",
    removeTitle: "Remove {name}",
    removeHint: "The repository leaves this list. Its files stay unless you select them.",
    removeClone: "Also delete the clone",
    removeCloneHint: "The downloaded copy of the repository. The server is not changed.",
    removeIntegration: "Also delete the installed integration",
    removeIntegrationHint:
      "Its folder in custom_components becomes the backup and replaces the previous one.",
    inUse:
      "The integration is still set up in Home Assistant. Delete it under Devices & services first, otherwise Home Assistant reports an error after the restart.",
    removeAction: "Remove",
    removing: "Removing…",
    retry: "Try again",
  },
  de: {
    menu: "Menü öffnen",
    add: "Repository hinzufügen",
    refresh: "Nach neuen Commits suchen",
    empty: "Noch keine Repositories",
    emptyHint:
      "Füge das Git-Repository deiner Custom Integration hinzu, um jeden Branch, Tag oder Commit davon zu installieren.",
    url: "Repository-URL",
    urlHint: "HTTP- oder HTTPS-Adresse wie bei git clone.",
    token: "Zugriffstoken",
    tokenHint: "Nur für private Repositories nötig. Lesezugriff genügt.",
    state: "Stand",
    branches: "Branches",
    tags: "Tags",
    commit: "Commit",
    commitOther: "Anderer Commit…",
    sha: "Vollständiger SHA des Commits",
    path: "Pfad im Repository",
    pathHint:
      "Ordner mit der manifest.json. Leer lassen, um custom_components zu durchsuchen. Ein einzelner Punkt steht für das Hauptverzeichnis.",
    integration: "Integration",
    several: "Das Repository enthält mehrere Integrationen. Wähle eine aus.",
    replaceHint:
      "Ein vorhandener Ordner der Integration in custom_components wird ersetzt und als Backup aufgehoben.",
    next: "Weiter",
    back: "Zurück",
    cancel: "Abbrechen",
    install: "Installieren",
    reading: "Repository wird gelesen…",
    installing: "Wird installiert…",
    checking: "Suche nach neuen Commits…",
    installed: "Installiert: {sha}",
    notInstalled: "Nicht installiert",
    upToDate: "Aktuell",
    pinned: "Fester Stand, keine Updates",
    gone: "Den Branch gibt es auf dem Server nicht mehr.",
    updates: "Neue Commits",
    otherCommit: "Der Branch zeigt jetzt auf {sha}.",
    more: "und weitere",
    update: "Aktualisieren",
    private: "mit Token",
    remove: "Entfernen…",
    removeTitle: "{name} entfernen",
    removeHint:
      "Das Repository verschwindet aus dieser Liste. Seine Dateien bleiben, wenn du sie nicht auswählst.",
    removeClone: "Auch den Klon löschen",
    removeCloneHint:
      "Die heruntergeladene Kopie des Repositorys. Auf dem Server ändert sich nichts.",
    removeIntegration: "Auch die installierte Integration löschen",
    removeIntegrationHint:
      "Ihr Ordner in custom_components wird zum Backup und ersetzt das bisherige.",
    inUse:
      "Die Integration ist in Home Assistant noch eingerichtet. Lösche sie zuerst unter „Geräte & Dienste“, sonst meldet Home Assistant nach dem Neustart einen Fehler.",
    removeAction: "Entfernen",
    removing: "Wird entfernt…",
    retry: "Erneut versuchen",
  },
};

const STYLE = `
  :host {
    display: block;
    min-height: 100vh;
    background: var(--primary-background-color);
    color: var(--primary-text-color);
    font-family: var(--ha-font-family-body, Roboto, sans-serif);
    font-size: 14px;
    line-height: 1.5;
  }
  * { box-sizing: border-box; }
  [hidden] { display: none !important; }
  header {
    position: sticky; top: 0; z-index: 1;
    display: flex; align-items: center; gap: 12px;
    min-height: var(--header-height, 56px); padding: 8px 16px;
    background: var(--app-header-background-color, var(--primary-color));
    color: var(--app-header-text-color, #fff);
  }
  h1 { flex: 1; margin: 0; font-size: 20px; font-weight: 400; }
  header button { color: inherit; border-color: currentColor; background: none; }
  main { max-width: 800px; margin: 0 auto; padding: 16px; }
  main > * { display: grid; gap: 16px; }
  main > :not(:empty) { margin-bottom: 16px; }
  .card {
    padding: 16px;
    background: var(--ha-card-background, var(--card-background-color, #fff));
    border: 1px solid var(--ha-card-border-color, var(--divider-color));
    border-radius: var(--ha-card-border-radius, 12px);
  }
  .card > * + * { margin-top: 12px; }
  h2 { margin: 0; font-size: 18px; font-weight: 500; overflow-wrap: anywhere; }
  .muted, small { color: var(--secondary-text-color); overflow-wrap: anywhere; }
  small { display: block; margin-top: 4px; font-size: 12px; font-weight: 400; }
  a { color: var(--primary-color); }
  .state { display: grid; gap: 12px; justify-items: start; }
  .state label { width: 100%; }
  .row { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
  .spread { justify-content: space-between; }
  .error { color: var(--error-color, #db4437); }
  label { display: block; font-weight: 500; }
  label.check { display: grid; grid-template-columns: auto 1fr; gap: 0 10px; }
  label.check input { width: 20px; min-height: 20px; margin: 0; }
  label.check small { grid-column: 2; }
  .remove { padding-top: 12px; border-top: 1px solid var(--divider-color); }
  .remove > * + * { margin-top: 12px; }
  .warning { padding-left: 12px; border-left: 4px solid var(--warning-color, #ffa600); }
  input, select {
    display: block; width: 100%; min-height: 40px; margin-top: 4px; padding: 8px;
    font: inherit; font-weight: 400; color: inherit;
    background: var(--primary-background-color);
    border: 1px solid var(--divider-color); border-radius: 6px;
  }
  button {
    min-height: 40px; padding: 8px 14px; cursor: pointer;
    font: inherit; font-weight: 500; color: var(--primary-color);
    background: none; border: 1px solid var(--divider-color); border-radius: 6px;
  }
  button.primary {
    color: var(--text-primary-color, #fff);
    background: var(--primary-color); border-color: var(--primary-color);
  }
  button:disabled, select:disabled, input:disabled { opacity: 0.5; cursor: default; }
  :focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }
  header :focus-visible { outline-color: currentColor; }
  ul { margin: 4px 0 0; padding-left: 20px; overflow-wrap: anywhere; }
  code { font-family: var(--ha-font-family-code, monospace); font-size: 13px; }
`;

/** Create an element. Children that are strings become text. */
function h(tag, props = {}, ...children) {
  const element = Object.assign(document.createElement(tag), props);
  element.append(...children.flat().filter((c) => c !== null && c !== undefined));
  return element;
}

const short = (sha) => sha.slice(0, 7);

class DevTurnoutPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._repositories = null;
    this._loadError = null;
    // By domain: the last answer of the server, the last error, and what is
    // running at the moment.
    this._checks = {};
    this._errors = {};
    this._busy = {};
    // By domain: the state that is chosen but not installed yet. Kept here,
    // because each change of a card draws it anew.
    this._picks = {};
    // By domain: what to delete, while the user is asked about it.
    this._removals = {};
    this._onReady = () => this._load();
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (first) this._start();
  }

  set narrow(narrow) {
    this._narrow = narrow;
    if (this._menu) this._menu.hidden = !narrow;
  }

  connectedCallback() {
    this._listen();
  }

  disconnectedCallback() {
    this._connection?.removeEventListener("ready", this._onReady);
    this._connection = null;
  }

  /** Load again after the connection was lost, for example by a restart. */
  _listen() {
    if (this._connection || !this._hass || !this.isConnected) return;
    this._connection = this._hass.connection;
    this._connection.addEventListener("ready", this._onReady);
  }

  _t(key, values = {}) {
    const german = (this._hass.language || "").startsWith("de");
    return TEXTS[german ? "de" : "en"][key].replace(
      /\{(\w+)\}/g,
      (_, name) => values[name],
    );
  }

  _call(type, data = {}) {
    return this._hass.callWS({ type: `${DOMAIN}/${type}`, ...data });
  }

  _message(err) {
    const key = err?.translation_key;
    return (
      (key &&
        this._hass.localize(
          `component.${err.translation_domain}.exceptions.${key}.message`,
          err.translation_placeholders,
        )) ||
      err?.message ||
      String(err)
    );
  }

  async _start() {
    this._menu = h("button", {
      textContent: "☰",
      ariaLabel: this._t("menu"),
      hidden: !this._narrow,
      onclick: () =>
        this.dispatchEvent(
          new CustomEvent("hass-toggle-menu", { bubbles: true, composed: true }),
        ),
    });
    this._refresh = h("button", {
      textContent: "↻",
      title: this._t("refresh"),
      ariaLabel: this._t("refresh"),
      onclick: () => this._load(),
    });
    this._form = h("div");
    this._list = h("div");
    this.shadowRoot.append(
      h("style", { textContent: STYLE }),
      h("header", {}, this._menu, h("h1", {}, "Dev Turnout for Git"), this._refresh),
      h("main", {}, this._form, this._list),
    );
    this._listen();
    this._showAddButton();
    // Errors are translated with the texts of the integration.
    try {
      await this._hass.loadBackendTranslation("exceptions", DOMAIN);
    } catch (err) {
      console.warn("Dev Turnout for Git: no translations", err);
    }
    await this._load();
  }

  /** Read the list, then ask all servers. */
  async _load() {
    if (await this._loadList()) {
      await Promise.all(this._repositories.map((r) => this._check(r.domain)));
    }
  }

  async _loadList() {
    try {
      this._repositories = await this._call("list");
      this._loadError = null;
    } catch (err) {
      this._loadError = this._message(err);
    }
    this._render();
    return !this._loadError;
  }

  _check(domain) {
    return this._run(domain, "checking", async () => {
      this._checks[domain] = await this._call("check", { domain });
    });
  }

  async _install(domain, ref) {
    const done = await this._run(domain, "installing", () =>
      this._call("install", { domain, ref }),
    );
    if (!done) return;
    delete this._checks[domain];
    delete this._picks[domain];
    await this._loadList();
    await this._check(domain);
  }

  async _askRemove(domain) {
    this._removals[domain] = { clone: false, integration: false };
    // The integration may have been set up or deleted since the last time.
    await this._loadList();
    this._list.querySelector(`[data-domain="${domain}"] .remove input`)?.focus();
  }

  async _remove(domain) {
    const request = { domain, ...this._removals[domain] };
    if (await this._run(domain, "removing", () => this._call("remove", request))) {
      delete this._checks[domain];
      delete this._removals[domain];
      delete this._picks[domain];
      await this._loadList();
    }
  }

  /** Run one action of a repository at a time and show its error. */
  async _run(domain, activity, action) {
    if (this._busy[domain]) return false;
    this._busy[domain] = activity;
    delete this._errors[domain];
    this._render();
    try {
      await action();
      return true;
    } catch (err) {
      this._errors[domain] = this._message(err);
      return false;
    } finally {
      delete this._busy[domain];
      this._render();
    }
  }

  _render() {
    const repositories = this._repositories || [];
    this._refresh.hidden = !repositories.length;
    this._refresh.disabled = Object.keys(this._busy).length > 0;

    if (this._loadError) {
      this._list.replaceChildren(
        h(
          "div",
          { className: "card" },
          h("div", { className: "error", role: "alert" }, this._loadError),
          h("button", {
            textContent: this._t("retry"),
            onclick: () => this._load(),
          }),
        ),
      );
    } else if (this._repositories && !repositories.length) {
      this._list.replaceChildren(
        h(
          "div",
          { className: "card" },
          h("h2", {}, this._t("empty")),
          h("div", { className: "muted" }, this._t("emptyHint")),
        ),
      );
    } else {
      this._list.replaceChildren(...repositories.map((r) => this._card(r)));
    }
  }

  _card(repository) {
    const { domain, name, url, ref, installed_sha: installed } = repository;
    const busy = this._busy[domain];
    const error = this._errors[domain];
    const check = this._checks[domain];
    const outdated =
      installed && check?.latest_sha && check.latest_sha !== installed;

    let status = null;
    if (busy) status = this._t(busy);
    else if (!check || !installed) status = null;
    else if (!check.latest_sha) status = this._t("gone");
    else if (!ref.startsWith(BRANCH)) status = this._t("pinned");
    else if (!outdated) status = this._t("upToDate");

    const card = h(
      "section",
      { className: "card" },
      h(
        "div",
        {},
        h("h2", {}, name),
        h(
          "div",
          { className: "muted" },
          `${domain} · `,
          h("a", { href: url, target: "_blank", rel: "noreferrer" }, url),
          repository.has_token ? ` · ${this._t("private")}` : "",
        ),
      ),
      this._refPicker({
        refs: check?.refs || [],
        current: ref,
        disabled: Boolean(busy),
        domain,
      }),
      h(
        "div",
        { className: "muted", ariaLive: "polite" },
        installed
          ? this._t("installed", { sha: short(installed) })
          : this._t("notInstalled"),
        status ? ` · ${status}` : "",
      ),
      error ? h("div", { className: "error", role: "alert" }, error) : null,
      outdated
        ? h(
            "div",
            {},
            check.changes.length
              ? [
                  h("strong", {}, this._t("updates")),
                  h(
                    "ul",
                    {},
                    check.changes.map((c) =>
                      h("li", {}, h("code", {}, short(c.sha)), ` ${c.subject}`),
                    ),
                    check.more_changes ? h("li", {}, this._t("more")) : null,
                  ),
                ]
              : this._t("otherCommit", { sha: short(check.latest_sha) }),
          )
        : null,
      this._removals[domain]
        ? this._removeForm(repository, Boolean(busy))
        : h(
            "div",
            { className: "row spread" },
            // A chosen state has its own button to install it.
            (outdated || !installed) && !this._picks[domain]
              ? h("button", {
                  className: "primary",
                  textContent: this._t(installed ? "update" : "install"),
                  disabled: Boolean(busy),
                  onclick: () => this._install(domain, ref),
                })
              : h("span"),
            h("button", {
              textContent: this._t("remove"),
              disabled: Boolean(busy),
              onclick: () => this._askRemove(domain),
            }),
          ),
    );
    card.dataset.domain = domain;
    return card;
  }

  /** Ask what to delete together with the repository. */
  _removeForm({ domain, name, in_use: inUse }, disabled) {
    const choice = this._removals[domain];
    const warning = h(
      "div",
      { className: "warning", role: "alert", hidden: !(inUse && choice.integration) },
      this._t("inUse"),
    );
    // The choice is kept here, because each change of a card draws it anew.
    const check = (key, label, hint) =>
      h(
        "label",
        { className: "check" },
        h("input", {
          type: "checkbox",
          disabled,
          checked: choice[key],
          onchange: (event) => {
            choice[key] = event.target.checked;
            warning.hidden = !(inUse && choice.integration);
          },
        }),
        label,
        h("small", {}, hint),
      );
    return h(
      "div",
      { className: "remove" },
      h("strong", {}, this._t("removeTitle", { name })),
      h("div", { className: "muted" }, this._t("removeHint")),
      check("clone", this._t("removeClone"), this._t("removeCloneHint")),
      check(
        "integration",
        this._t("removeIntegration"),
        this._t("removeIntegrationHint"),
      ),
      warning,
      h(
        "div",
        { className: "row" },
        h("button", {
          className: "primary",
          textContent: this._t("removeAction"),
          disabled,
          onclick: () => this._remove(domain),
        }),
        h("button", {
          textContent: this._t("cancel"),
          disabled,
          onclick: () => {
            delete this._removals[domain];
            this._render();
          },
        }),
      ),
    );
  }

  /**
   * A list of branches and tags, with a field for the SHA of a commit.
   *
   * With a `domain`, another choice can be installed or cancelled. Without it,
   * read `value()`.
   */
  _refPicker({ refs, current, disabled, domain }) {
    const pick = domain && this._picks[domain];
    const selected = pick ? pick.ref : current;
    const option = (ref, prefix) =>
      h("option", { value: ref, selected: ref === selected }, ref.slice(prefix.length));
    const group = (label, prefix) => {
      const members = refs.filter((ref) => ref.startsWith(prefix));
      // The chosen one is shown even if the server does not have it any more.
      for (const ref of new Set([selected, current])) {
        if (ref?.startsWith(prefix) && !refs.includes(ref)) members.unshift(ref);
      }
      return members.length
        ? h("optgroup", { label }, members.map((ref) => option(ref, prefix)))
        : null;
    };
    const isCommit = current && !current.startsWith("refs/");
    const select = h(
      "select",
      { disabled },
      group(this._t("branches"), BRANCH),
      group(this._t("tags"), TAG),
      h(
        "optgroup",
        { label: this._t("commit") },
        isCommit
          ? h(
              "option",
              { value: current, selected: selected === current },
              short(current),
            )
          : null,
        h(
          "option",
          { value: COMMIT, selected: selected === COMMIT },
          this._t("commitOther"),
        ),
      ),
    );
    const sha = h("input", {
      disabled,
      required: selected === COMMIT,
      value: pick?.sha || "",
      autocomplete: "off",
      spellcheck: false,
      pattern: "\\s*[0-9a-fA-F]{40}\\s*",
    });
    const field = h("label", { hidden: selected !== COMMIT }, this._t("sha"), sha);
    const value = () => (select.value === COMMIT ? sha.value.trim() : select.value);
    const buttons = pick
      ? h(
          "div",
          { className: "row" },
          h("button", {
            className: "primary",
            disabled,
            textContent: this._t("install"),
            onclick: () => sha.reportValidity() && this._install(domain, value()),
          }),
          h("button", {
            disabled,
            textContent: this._t("cancel"),
            onclick: () => this._pick(domain, null),
          }),
        )
      : null;
    if (pick) sha.oninput = () => (pick.sha = sha.value);
    select.onchange = () => {
      const other = select.value === COMMIT;
      if (domain) {
        this._pick(domain, select.value === current ? null : select.value);
        return;
      }
      field.hidden = !other;
      sha.required = other;
      if (other) sha.focus();
    };
    const element = h(
      "div",
      { className: "state" },
      h("label", {}, this._t("state"), select),
      field,
      buttons,
    );
    element.value = value;
    return element;
  }

  /** Choose a state without installing it; null returns to the current one. */
  _pick(domain, ref) {
    if (ref) this._picks[domain] = { ref, sha: "" };
    else delete this._picks[domain];
    // An error of the last attempt does not belong to the new choice.
    delete this._errors[domain];
    this._render();
    const target = ref === COMMIT ? "input" : "select";
    this._list.querySelector(`[data-domain="${domain}"] .state ${target}`)?.focus();
  }

  _showAddButton() {
    this._form.replaceChildren(
      h(
        "div",
        {},
        h("button", {
          className: "primary",
          textContent: this._t("add"),
          onclick: () => this._showRemoteForm(),
        }),
      ),
    );
  }

  _field(label, hint, props) {
    const input = h("input", { autocomplete: "off", spellcheck: false, ...props });
    return [input, h("label", {}, label, input, h("small", {}, hint))];
  }

  /**
   * Show a step of adding a repository.
   *
   * `submit` returns after it has shown the next step, or throws an error.
   */
  _showForm({ content, action, activity, back, submit }) {
    const status = h("div", { ariaLive: "polite" });
    const form = h(
      "form",
      { className: "card" },
      h("h2", {}, this._t("add")),
      content,
      status,
      h(
        "div",
        { className: "row" },
        h("button", { className: "primary", type: "submit", textContent: action }),
        back
          ? h("button", { type: "button", textContent: this._t("back"), onclick: back })
          : null,
        h("button", {
          type: "button",
          textContent: this._t("cancel"),
          onclick: () => this._showAddButton(),
        }),
      ),
    );
    form.onsubmit = async (event) => {
      event.preventDefault();
      // Not form.elements: a polyfill of Home Assistant breaks its iterator.
      const controls = form.querySelectorAll("input, select, button");
      for (const control of controls) control.disabled = true;
      status.className = "muted";
      status.textContent = activity;
      try {
        await submit();
      } catch (err) {
        for (const control of controls) control.disabled = false;
        status.className = "error";
        status.textContent = this._message(err);
      }
    };
    this._form.replaceChildren(form);
    form.querySelector("input, select")?.focus();
  }

  _showRemoteForm(previous = {}) {
    const [url, urlField] = this._field(this._t("url"), this._t("urlHint"), {
      type: "url",
      required: true,
      value: previous.url || "",
    });
    const [token, tokenField] = this._field(this._t("token"), this._t("tokenHint"), {
      type: "password",
      autocomplete: "new-password",
      value: previous.token || "",
    });
    this._showForm({
      content: [urlField, tokenField],
      action: this._t("next"),
      activity: this._t("reading"),
      submit: async () => {
        const remote = { url: url.value.trim(), token: token.value.trim() };
        const answer = await this._call("refs", remote);
        this._showSourceForm(remote, answer);
      },
    });
  }

  _showSourceForm(remote, { refs, default: main }) {
    const picker = this._refPicker({ refs, current: main || refs[0] });
    const [path, pathField] = this._field(this._t("path"), this._t("pathHint"), {});
    this._showForm({
      content: [
        h("div", { className: "muted" }, remote.url),
        picker,
        pathField,
        h("div", { className: "muted" }, this._t("replaceHint")),
      ],
      action: this._t("install"),
      activity: this._t("installing"),
      back: () => this._showRemoteForm(remote),
      submit: () =>
        this._add({ ...remote, ref: picker.value(), path: path.value.trim() }, () =>
          this._showSourceForm(remote, { refs, default: main }),
        ),
    });
  }

  _showChoiceForm(request, choices, back) {
    const select = h(
      "select",
      {},
      choices.map((c) => h("option", { value: c.path }, `${c.name} (${c.domain})`)),
    );
    this._showForm({
      content: [
        h("div", {}, this._t("several")),
        h("label", {}, this._t("integration"), select),
      ],
      action: this._t("install"),
      activity: this._t("installing"),
      back,
      submit: () => this._add({ ...request, path: select.value }, back),
    });
  }

  async _add(request, back) {
    const { choices } = await this._call("add", request);
    if (choices.length) {
      this._showChoiceForm(request, choices, back);
      return;
    }
    this._showAddButton();
    await this._load();
  }
}

if (!customElements.get("dev-turnout-panel")) {
  customElements.define("dev-turnout-panel", DevTurnoutPanel);
}
