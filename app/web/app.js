// A thin client for the API. It decides nothing about permissions: the server does.
// Server text is only ever set with textContent, so a document cannot run scripts here.

let token = null; // kept in memory only, so a page refresh logs you out

const $ = (id) => document.getElementById(id);

async function api(path, options = {}) {
  const headers = { "content-type": "application/json" };
  if (token) headers.authorization = `Bearer ${token}`;
  const response = await fetch(path, { ...options, headers });
  const body = await response.json().catch(() => ({}));
  return { ok: response.ok, status: response.status, body };
}

function show(title, meta, content) {
  $("title").textContent = title;
  $("meta").textContent = meta;
  $("content").textContent = content;
}

function logOut(message = "") {
  token = null;
  $("documents").replaceChildren();
  $("document-id").value = "";
  show("No document selected", "", "");
  $("login-error").textContent = message;
  $("app-view").hidden = $("who").hidden = true;
  $("login-view").hidden = false;
}

async function openDocument(id) {
  const { ok, status, body } = await api(`/documents/${encodeURIComponent(id)}`);
  if (status === 401) return logOut("Your session ended. Log in again.");
  if (!ok) return show(`${status}: not available`, "", "No such document, or you may not read it.");
  show(body.title, `${body.visibility} · ID ${body.id}`, body.content);
}

function documentRow(doc) {
  const button = document.createElement("button");
  const name = document.createElement("span");
  const badge = document.createElement("span");
  name.textContent = doc.title;
  badge.textContent = doc.visibility;
  badge.className = "badge";
  badge.dataset.visibility = doc.visibility;
  button.append(name, badge);
  button.addEventListener("click", () => {
    document.querySelectorAll("li button").forEach((b) => b.classList.remove("selected"));
    button.classList.add("selected");
    openDocument(doc.id);
  });
  const item = document.createElement("li");
  item.append(button);
  return item;
}

$("login").addEventListener("submit", async (event) => {
  event.preventDefault();
  $("login-error").textContent = "";
  const credentials = { email: $("email").value, password: $("password").value };
  const login = await api("/login", { method: "POST", body: JSON.stringify(credentials) });
  if (!login.ok) {
    $("login-error").textContent = "Invalid email or password";
    return;
  }
  token = login.body.access_token;
  $("password").value = "";

  const [me, documents] = await Promise.all([api("/me"), api("/documents")]);
  if (!me.ok || !documents.ok) return logOut("Could not load your documents.");
  $("user-name").textContent = me.body.name;
  $("user-role").textContent = me.body.memberships.map((m) => m.role).join(", ");
  $("documents").replaceChildren(...documents.body.map(documentRow));
  $("login-view").hidden = true;
  $("app-view").hidden = $("who").hidden = false;
});

$("by-id").addEventListener("submit", (event) => {
  event.preventDefault();
  openDocument($("document-id").value.trim());
});

$("logout").addEventListener("click", () => logOut());
