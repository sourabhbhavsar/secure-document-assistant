// A thin client for the API. It decides nothing about permissions: the server does.
// Server text is only ever set with textContent, so a document cannot run scripts here.

let token = null; // kept in memory only, so a page refresh logs you out
let workspaceId = null; // where uploads go; the server still checks it
let openId = null;
let poll = null;

const $ = (id) => document.getElementById(id);

async function api(path, options = {}) {
  // For a file upload the browser sets the content type itself.
  const headers = typeof options.body === "string" ? { "content-type": "application/json" } : {};
  if (token) headers.authorization = `Bearer ${token}`;
  const response = await fetch(path, { ...options, headers });
  const body = await response.json().catch(() => ({}));
  return { ok: response.ok, status: response.status, body };
}

function clearResults(message = "") {
  $("results").replaceChildren();
  $("search-message").textContent = message;
}

function passageRow(passage) {
  const button = document.createElement("button");
  const heading = document.createElement("span");
  const text = document.createElement("span");
  let pages = "";
  if (passage.page) {
    pages =
      passage.page_end > passage.page
        ? `, pages ${passage.page}-${passage.page_end}`
        : `, page ${passage.page}`;
  }
  heading.textContent = `${passage.title}${pages} · similarity ${passage.similarity.toFixed(2)}`;
  text.textContent = passage.text;
  text.className = "passage";
  button.append(heading, text);
  button.addEventListener("click", () => openDocument(passage.document_id));
  const item = document.createElement("li");
  item.append(button);
  return item;
}

function show(title, meta, content) {
  $("title").textContent = title;
  $("meta").textContent = meta;
  $("content").textContent = content;
  $("delete").hidden = true; // shown again only for a document you may delete
  $("warning").hidden = true;
}

function logOut(message = "") {
  token = workspaceId = openId = null;
  clearTimeout(poll);
  $("upload").reset();
  $("upload").hidden = true;
  $("upload-message").textContent = "";
  $("documents").replaceChildren();
  $("search").reset();
  clearResults();
  $("document-id").value = "";
  show("No document selected", "", "");
  $("login-error").textContent = message;
  $("app-view").hidden = $("who").hidden = true;
  $("login-view").hidden = false;
}

async function openDocument(id) {
  openId = id;
  const { ok, status, body } = await api(`/documents/${encodeURIComponent(id)}`);
  if (status === 401) return logOut("Your session ended. Log in again.");
  if (!ok) return show(`${status}: not available`, "", "No such document, or you may not read it.");
  let text = body.content;
  if (body.status === "failed") text = body.error ?? "Processing failed.";
  else if (body.status !== "ready") text = `This file is ${body.status}.`;
  show(body.title, `${body.visibility} · ${body.status} · ID ${body.id}`, text);
  $("delete").hidden = !body.can_delete;
  if (body.warnings.length) {
    $("warning").textContent =
      `Check this file: it contains text that ${body.warnings.join(", and that ")}.`;
    $("warning").hidden = false;
  }
}

function documentRow(doc) {
  const button = document.createElement("button");
  const name = document.createElement("span");
  const badge = document.createElement("span");
  name.textContent = doc.title;
  badge.textContent =
    doc.status === "ready" ? doc.visibility : `${doc.visibility} · ${doc.status}`;
  badge.className = "badge";
  badge.dataset.visibility = doc.visibility;
  if (doc.id === openId) button.classList.add("selected");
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

// While anything is still being processed, ask again every two seconds.
async function loadDocuments() {
  clearTimeout(poll);
  const session = token;
  const { ok, status, body } = await api("/documents");
  if (session !== token) return true; // logged out or switched user meanwhile
  if (status === 401) logOut("Your session ended. Log in again.");
  if (!ok) return false;
  $("documents").replaceChildren(...body.map(documentRow));
  const open = body.find((d) => d.id === openId);
  if (open && $("meta").textContent && !$("meta").textContent.includes(open.status)) {
    openDocument(openId);
  }
  if (body.some((d) => ["queued", "processing"].includes(d.status))) {
    poll = setTimeout(loadDocuments, 2000);
  }
  return true;
}

$("upload").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = new FormData();
  form.append("file", $("file").files[0]);
  form.append("workspace_id", workspaceId);
  form.append("visibility", $("share").checked ? "workspace" : "private");
  $("upload-message").textContent = "Uploading…";
  const { ok, status, body } = await api("/documents", { method: "POST", body: form });
  if (status === 401) return logOut("Your session ended. Log in again.");
  if (!ok) {
    const reason = typeof body.detail === "string" ? body.detail : "Upload failed";
    $("upload-message").textContent = reason;
    return;
  }
  $("upload").reset();
  $("upload-message").textContent = body.duplicate
    ? `You already uploaded this file as ${body.title} (${body.visibility}).`
    : `${body.title} is ${body.status}.`;
  await loadDocuments();
});

$("login").addEventListener("submit", async (event) => {
  event.preventDefault();
  $("login-error").textContent = "";
  const credentials = { email: $("email").value, password: $("password").value };
  const login = await api("/login", { method: "POST", body: JSON.stringify(credentials) });
  if (!login.ok) {
    $("login-error").textContent =
      login.status === 401
        ? "Invalid email or password"
        : `Server error ${login.status}. Check the terminal running the app.`;
    return;
  }
  token = login.body.access_token;
  $("password").value = "";

  const [me, loaded] = await Promise.all([api("/me"), loadDocuments()]);
  if (!me.ok || !loaded) return logOut("Could not load your documents.");
  const writable = me.body.memberships.find((m) => ["owner", "editor"].includes(m.role));
  workspaceId = writable?.workspace_id ?? null;
  $("upload").hidden = !writable;
  $("user-name").textContent = me.body.name;
  $("user-role").textContent = me.body.memberships.map((m) => m.role).join(", ");
  $("login-view").hidden = true;
  $("app-view").hidden = $("who").hidden = false;
});

$("delete").addEventListener("click", async () => {
  const id = openId;
  if (!window.confirm(`Delete "${$("title").textContent}"? This cannot be undone.`)) return;
  const { ok, status } = await api(`/documents/${encodeURIComponent(id)}`, { method: "DELETE" });
  if (status === 401) return logOut("Your session ended. Log in again.");
  if (!ok) return show(`${status}: not deleted`, "", "The document was not deleted.");
  openId = null;
  clearResults(); // they may quote the deleted file
  show("Document deleted", "", "");
  await loadDocuments();
});

$("search").addEventListener("submit", async (event) => {
  event.preventDefault();
  clearResults("Searching…");
  const session = token;
  const question = $("question").value;
  const { ok, status, body } = await api("/search", {
    method: "POST",
    body: JSON.stringify({ question }),
  });
  if (session !== token) return; // logged out or switched user meanwhile
  if (status === 401) return logOut("Your session ended. Log in again.");
  if (!ok) {
    return clearResults(typeof body.detail === "string" ? body.detail : "Search failed");
  }
  clearResults(body.length ? "Closest passages first." : "No passages to search yet.");
  $("results").replaceChildren(...body.map(passageRow));
});

$("by-id").addEventListener("submit", (event) => {
  event.preventDefault();
  openDocument($("document-id").value.trim());
});

$("logout").addEventListener("click", () => logOut());
