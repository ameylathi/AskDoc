// Grab references to the HTML elements we interact with
const uploadForm = document.getElementById("upload-form");
const pdfInput = document.getElementById("pdf-input");
const uploadBtn = document.getElementById("upload-btn");
const clearBtn = document.getElementById("clear-btn");
const uploadStatus = document.getElementById("upload-status");

const chatBox = document.getElementById("chat-box");
const chatForm = document.getElementById("chat-form");
const questionInput = document.getElementById("question-input");
const sendBtn = document.getElementById("send-btn");
const themeToggleBtn = document.getElementById("theme-toggle");

// Apply dark or light mode to the page and update the toggle button label
function applyTheme(isDark) {
  document.body.classList.toggle("dark", isDark);
  themeToggleBtn.textContent = isDark ? "☀️ Light mode" : "🌙 Dark mode";
}

// Restore saved theme from localStorage, or match system theme on first visit
function loadInitialTheme() {
  const savedTheme = localStorage.getItem("theme");
  if (savedTheme === "dark") {
    applyTheme(true);
    return;
  }
  if (savedTheme === "light") {
    applyTheme(false);
    return;
  }

  // No saved choice yet: follow the operating system's dark/light setting
  const systemPrefersDark = window.matchMedia("(prefers-color-scheme: dark)").matches;
  applyTheme(systemPrefersDark);
}

// Switch themes when the toggle button is clicked and remember the choice
function handleThemeToggle() {
  const isDark = !document.body.classList.contains("dark");
  applyTheme(isDark);
  localStorage.setItem("theme", isDark ? "dark" : "light");
}

// Show an upload status message with optional "success" or "error" styling
function setUploadStatus(text, statusType = "") {
  uploadStatus.textContent = text;
  uploadStatus.className = "upload-status";
  if (statusType) {
    uploadStatus.classList.add(statusType);
  }
}

// Create and append a chat bubble to the chat box, then return it
function addMessage(sender, text) {
  const messageDiv = document.createElement("div");
  messageDiv.className = `message ${sender}-message`;

  const textContainer = document.createElement("div");
  textContainer.className = "message-text";
  // Keep plain textContent here so user messages never render raw HTML
  textContainer.textContent = text;

  messageDiv.appendChild(textContainer);
  chatBox.appendChild(messageDiv);

  // Keep the newest message visible at the bottom
  chatBox.scrollTop = chatBox.scrollHeight;
  return messageDiv;
}

// Convert a markdown string to safe HTML and display it inside a bot bubble
function renderMarkdown(element, markdownText) {
  if (window.marked && window.DOMPurify) {
    const rawHtml = window.marked.parse(markdownText);
    element.innerHTML = window.DOMPurify.sanitize(rawHtml);
  } else {
    element.textContent = markdownText;
  }
}

// Render a "Sources" section (file name + page number) inside a bot message bubble
function appendSources(messageDiv, sources) {
  if (!sources || sources.length === 0) {
    return;
  }

  const sourcesSection = document.createElement("div");
  sourcesSection.className = "sources-section";

  const title = document.createElement("p");
  title.className = "sources-title";
  title.textContent = "Sources";
  sourcesSection.appendChild(title);

  const badgesList = document.createElement("div");
  badgesList.className = "citations";

  for (const source of sources) {
    const badge = document.createElement("span");
    badge.className = "citation-badge";
    badge.textContent = `${source.file_name} · Page ${source.page_number}`;
    badgesList.appendChild(badge);
  }

  sourcesSection.appendChild(badgesList);
  messageDiv.appendChild(sourcesSection);
  chatBox.scrollTop = chatBox.scrollHeight;
}

// Handle PDF file upload when the user submits the upload form
async function handleUpload(event) {
  event.preventDefault();

  const selectedFile = pdfInput.files[0];
  if (!selectedFile) {
    setUploadStatus("Please choose a PDF file first.", "error");
    return;
  }

  // Send the file as multipart/form-data to POST /upload
  const formData = new FormData();
  formData.append("file", selectedFile);

  uploadBtn.disabled = true;
  setUploadStatus("Uploading and indexing PDF... This may take a few seconds.");

  try {
    const response = await fetch("/upload", {
      method: "POST",
      body: formData,
    });
    const data = await response.json();

    if (!response.ok) {
      setUploadStatus(data.detail || "Upload failed.", "error");
      return;
    }

    setUploadStatus(
      `Active PDF: "${data.file_name}" (${data.chunks_created} chunks).`,
      "success"
    );
    clearBtn.disabled = false;
    pdfInput.value = "";
  } catch (error) {
    setUploadStatus("Could not reach the server. Is FastAPI running?", "error");
  } finally {
    uploadBtn.disabled = false;
  }
}

// Check on page load if a PDF is already indexed in Chroma from an earlier session
async function loadActiveDocument() {
  try {
    const response = await fetch("/document");
    const data = await response.json();

    if (data.file_name && data.chunks_count > 0) {
      setUploadStatus(
        `Active PDF: "${data.file_name}" (${data.chunks_count} chunks).`,
        "success"
      );
      clearBtn.disabled = false;
    } else {
      setUploadStatus("No PDF loaded. Upload a PDF to ask questions.");
      clearBtn.disabled = true;
    }
  } catch (error) {
    setUploadStatus("Could not check active PDF.");
  }
}

// Clear the currently indexed PDF from Chroma and data/ when Clear PDF is clicked
async function handleClear() {
  clearBtn.disabled = true;
  setUploadStatus("Clearing active PDF...");

  try {
    const response = await fetch("/document", { method: "DELETE" });
    if (!response.ok) {
      setUploadStatus("Failed to clear PDF.", "error");
      clearBtn.disabled = false;
      return;
    }

    pdfInput.value = "";
    setUploadStatus("Cleared. Upload a PDF to ask questions.");
  } catch (error) {
    setUploadStatus("Could not reach the server. Is FastAPI running?", "error");
    clearBtn.disabled = false;
  }
}

// Parse one SSE event block ("data: {...}") and return the JSON object, or null
function parseSseEvent(eventBlock) {
  for (const line of eventBlock.split("\n")) {
    if (line.startsWith("data: ")) {
      const jsonText = line.slice(6).trim();
      if (jsonText) {
        return JSON.parse(jsonText);
      }
    }
  }
  return null;
}

// Handle asking a question by streaming tokens from POST /ask/stream (SSE)
async function handleAsk(event) {
  event.preventDefault();

  const question = questionInput.value.trim();
  if (!question) {
    return;
  }

  // Show the user's question and a temporary loading bubble for the bot
  addMessage("user", question);
  questionInput.value = "";
  const botMessageDiv = addMessage("bot", "Thinking...");
  const textContainer = botMessageDiv.querySelector(".message-text");

  sendBtn.disabled = true;
  questionInput.disabled = true;

  try {
    const response = await fetch("/ask/stream", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question }),
    });

    if (!response.ok) {
      const errorData = await response.json();
      textContainer.textContent = errorData.detail || "Something went wrong.";
      botMessageDiv.classList.add("error-message");
      return;
    }

    // Read the Server-Sent Events stream chunk by chunk
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    let fullAnswer = "";

    while (true) {
      const { value, done } = await reader.read();
      if (done) {
        break;
      }

      buffer += decoder.decode(value, { stream: true });
      const eventBlocks = buffer.split("\n\n");
      // Keep the last incomplete piece in the buffer until more bytes arrive
      buffer = eventBlocks.pop();

      for (const block of eventBlocks) {
        const payload = parseSseEvent(block);
        if (!payload) {
          continue;
        }

        if (payload.type === "token") {
          fullAnswer += payload.text;
          renderMarkdown(textContainer, fullAnswer);
          chatBox.scrollTop = chatBox.scrollHeight;
        } else if (payload.type === "sources") {
          appendSources(botMessageDiv, payload.sources);
        } else if (payload.type === "error") {
          textContainer.textContent = payload.detail || "Streaming error.";
          botMessageDiv.classList.add("error-message");
        }
      }
    }
  } catch (error) {
    textContainer.textContent = "Could not reach the server. Is FastAPI running?";
    botMessageDiv.classList.add("error-message");
  } finally {
    sendBtn.disabled = false;
    questionInput.disabled = false;
    questionInput.focus();
  }
}

// Initialize theme and active PDF status on page load, and connect event listeners
loadInitialTheme();
loadActiveDocument();
themeToggleBtn.addEventListener("click", handleThemeToggle);
clearBtn.addEventListener("click", handleClear);
uploadForm.addEventListener("submit", handleUpload);
chatForm.addEventListener("submit", handleAsk);
