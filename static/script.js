// Grab references to the HTML elements we interact with
const uploadForm = document.getElementById("upload-form");
const pdfInput = document.getElementById("pdf-input");
const uploadBtn = document.getElementById("upload-btn");
const uploadStatus = document.getElementById("upload-status");

const chatBox = document.getElementById("chat-box");
const chatForm = document.getElementById("chat-form");
const questionInput = document.getElementById("question-input");
const sendBtn = document.getElementById("send-btn");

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

  const textParagraph = document.createElement("p");
  textParagraph.className = "message-text";
  // Use textContent (not innerHTML) so text is displayed safely
  textParagraph.textContent = text;

  messageDiv.appendChild(textParagraph);
  chatBox.appendChild(messageDiv);

  // Keep the newest message visible at the bottom
  chatBox.scrollTop = chatBox.scrollHeight;
  return messageDiv;
}

// Render citation pills (file name + page number) inside a bot message bubble
function appendCitations(messageDiv, citations) {
  if (!citations || citations.length === 0) {
    return;
  }

  const citationsDiv = document.createElement("div");
  citationsDiv.className = "citations";

  for (const source of citations) {
    const badge = document.createElement("span");
    badge.className = "citation-badge";
    badge.textContent = `${source.file_name} · Page ${source.page_number}`;
    citationsDiv.appendChild(badge);
  }

  messageDiv.appendChild(citationsDiv);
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
      `Ready: "${data.file_name}" indexed (${data.chunks_created} chunks).`,
      "success"
    );
    pdfInput.value = "";
  } catch (error) {
    setUploadStatus("Could not reach the server. Is FastAPI running?", "error");
  } finally {
    uploadBtn.disabled = false;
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
  const textParagraph = botMessageDiv.querySelector(".message-text");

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
      textParagraph.textContent = errorData.detail || "Something went wrong.";
      botMessageDiv.classList.add("error-message");
      return;
    }

    // Read the Server-Sent Events stream chunk by chunk
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    let isFirstToken = true;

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
          if (isFirstToken) {
            textParagraph.textContent = "";
            isFirstToken = false;
          }
          textParagraph.textContent += payload.text;
          chatBox.scrollTop = chatBox.scrollHeight;
        } else if (payload.type === "citations") {
          appendCitations(botMessageDiv, payload.citations);
        } else if (payload.type === "error") {
          textParagraph.textContent = payload.detail || "Streaming error.";
          botMessageDiv.classList.add("error-message");
        }
      }
    }
  } catch (error) {
    textParagraph.textContent = "Could not reach the server. Is FastAPI running?";
    botMessageDiv.classList.add("error-message");
  } finally {
    sendBtn.disabled = false;
    questionInput.disabled = false;
    questionInput.focus();
  }
}

// Connect form submissions to their handler functions
uploadForm.addEventListener("submit", handleUpload);
chatForm.addEventListener("submit", handleAsk);
