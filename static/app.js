(function () {
    "strict";

    const STORAGE_KEY = "orgmind-chats-v1";
    const THEME_KEY = "orgmind-theme";
    let chats = [];
    let activeChatId = null;
    let documents = [];
    let activeRequest = null;
    let currentStreamingMessage = null;

    const chatList = document.getElementById("chatList");
    const messagesEl = document.getElementById("messages");
    const emptyState = document.getElementById("emptyState");
    const questionInput = document.getElementById("questionInput");
    const chatForm = document.getElementById("chatForm");
    const sendButton = document.getElementById("sendButton");
    const stopButton = document.getElementById("stopButton");
    const documentList = document.getElementById("documentList");
    const documentSearch = document.getElementById("documentSearch");
    const pdfPanel = document.getElementById("pdfPanel");
    const pdfFrame = document.getElementById("pdfFrame");
    const pdfTitle = document.getElementById("pdfTitle");
    const appShell = document.getElementById("appShell");
    const sidebar = document.getElementById("sidebar");

    function safeStorageGet() {
        try {
            const raw = localStorage.getItem(STORAGE_KEY);
            if (!raw) return [];
            const parsed = JSON.parse(raw);
            return Array.isArray(parsed) ? parsed : [];
        } catch (_) {
            return [];
        }
    }

    function safeStorageSet() {
        try {
            localStorage.setItem(STORAGE_KEY, JSON.stringify(chats));
        } catch (_) {}
    }

    function getActiveChat() {
        return chats.find(chat => chat.id === activeChatId) || null;
    }

    function createChat(title) {
        const chat = {
            id: String(Date.now()) + "-" + Math.random().toString(16).slice(2),
            title: title || "New chat",
            messages: []
        };
        chats.unshift(chat);
        activeChatId = chat.id;
        safeStorageSet();
        renderAll();
        return chat;
    }

    function renderChatList() {
        chatList.replaceChildren();
        chats.forEach(chat => {
            const item = document.createElement("div");
            item.className = "chat-item" + (chat.id === activeChatId ? " active" : "");

            const title = document.createElement("button");
            title.type = "button";
            title.className = "chat-title";
            title.textContent = chat.title;
            title.addEventListener("click", () => {
                activeChatId = chat.id;
                renderAll();
            });

            const rename = document.createElement("button");
            rename.type = "button";
            rename.className = "chat-action";
            rename.textContent = "✎";
            rename.setAttribute("aria-label", "Rename chat");
            rename.addEventListener("click", () => {
                const nextTitle = prompt("Rename chat", chat.title);
                if (nextTitle && nextTitle.trim()) {
                    chat.title = nextTitle.trim();
                    safeStorageSet();
                    renderChatList();
                }
            });

            const remove = document.createElement("button");
            remove.type = "button";
            remove.className = "chat-action";
            remove.textContent = "×";
            remove.setAttribute("aria-label", "Delete chat");
            remove.addEventListener("click", () => {
                if (!confirm("Delete this chat?")) return;
                chats = chats.filter(candidate => candidate.id !== chat.id);
                if (activeChatId === chat.id) activeChatId = chats[0] ? chats[0].id : null;
                safeStorageSet();
                renderAll();
            });

            item.append(title, rename, remove);
            chatList.appendChild(item);
        });
    }

    function textElement(tag, className, text) {
        const element = document.createElement(tag);
        if (className) element.className = className;
        element.textContent = text;
        return element;
    }

    function openDocument(docName, filename, page) {
        pdfTitle.textContent = docName || filename;
        let url = "/docs/" + encodeURIComponent(filename);
        if (page) url += "#page=" + encodeURIComponent(String(page));
        pdfFrame.src = url;
        pdfPanel.hidden = false;
    }

    function renderSources(container, sources) {
        if (!Array.isArray(sources) || sources.length === 0) return;
        const details = document.createElement("details");
        details.className = "sources";
        details.appendChild(textElement("summary", "", "Sources (" + sources.length + ")"));
        sources.forEach(source => {
            const button = document.createElement("button");
            button.type = "button";
            button.className = "source-link";
            const docName = source.doc_name || "Document";
            const page = source.page;
            button.textContent = page ? docName + ", p. " + page : docName;
            button.addEventListener("click", () => {
                openDocument(docName, source.filename, page);
            });
            details.appendChild(button);
        });
        container.appendChild(details);
    }

    function renderMessages() {
        messagesEl.replaceChildren();
        const chat = getActiveChat();
        const messageList = chat ? chat.messages : [];
        emptyState.hidden = messageList.length > 0;

        messageList.forEach(message => {
            const row = document.createElement("div");
            row.className = "message message-" + message.role;
            if (message.role === "user") {
                const bubble = document.createElement("div");
                bubble.className = "bubble";
                bubble.textContent = message.content;
                row.appendChild(bubble);
            } else {
                const content = textElement("div", "assistant-content", message.content);
                row.appendChild(content);
                renderSources(row, message.sources);
                const actions = document.createElement("div");
                actions.className = "assistant-actions";
                const copy = document.createElement("button");
                copy.type = "button";
                copy.className = "copy-button";
                copy.textContent = "Copy";
                copy.addEventListener("click", () => {
                    navigator.clipboard && navigator.clipboard.writeText(message.content).catch(() => {});
                });
                actions.appendChild(copy);
                row.appendChild(actions);
            }
            messagesEl.appendChild(row);
        });
        const chatArea = document.getElementById("chatArea");
        chatArea.scrollTop = chatArea.scrollHeight;
    }

    function renderAll() {
        renderChatList();
        renderMessages();
    }

    function renderDocuments(filter) {
        documentList.replaceChildren();
        const query = (filter || "").toLowerCase().trim();
        documents
            .filter(document => document.doc_name.toLowerCase().includes(query))
            .forEach(document => {
                const button = document.createElement("button");
                button.type = "button";
                button.className = "document-item";
                button.textContent = document.doc_name;
                button.addEventListener("click", () => {
                    openDocument(document.doc_name, document.filename);
                });
                documentList.appendChild(button);
            });
    }

    async function loadDocuments() {
        try {
            const response = await fetch("/api/documents");
            if (!response.ok) throw new Error("Could not load documents");
            const data = await response.json();
            documents = Array.isArray(data) ? data : [];
            renderDocuments("");
        } catch (_) {
            documents = [];
            renderDocuments("");
        }
    }

    function historyForRequest(chat) {
        return chat.messages
            .filter(message => message.role === "user" || message.role === "assistant")
            .slice(-6)
            .map(message => ({ role: message.role, content: message.content }));
    }

    async function sendQuestion(question) {
        question = question.trim();
        if (!question || activeRequest) return;
        let chat = getActiveChat();
        if (!chat) chat = createChat(question);
        if (chat.title === "New chat") chat.title = question.slice(0, 80);

        chat.messages.push({ role: "user", content: question });
        chat.messages.push({ role: "assistant", content: "", sources: [] });
        safeStorageSet();
        renderAll();

        const assistantMessage = chat.messages[chat.messages.length - 1];
        currentStreamingMessage = assistantMessage;
        sendButton.hidden = true;
        stopButton.hidden = false;
        const controller = new AbortController();
        activeRequest = controller;

        try {
            const response = await fetch("/api/chat", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    question,
                    history: historyForRequest(chat).slice(0, -2)
                }),
                signal: controller.signal
            });
            if (!response.ok) {
                let errorText = "Unable to answer right now.";
                try {
                    const error = await response.json();
                    if (error.error) errorText = error.error;
                } catch (_) {}
                assistantMessage.content = errorText;
                safeStorageSet();
                renderMessages();
                return;
            }

            const reader = response.body.getReader();
            const decoder = new TextDecoder();
            let buffer = "";
            while (true) {
                const result = await reader.read();
                if (result.done) break;
                buffer += decoder.decode(result.value, { stream: true });
                const lines = buffer.split("\n");
                buffer = lines.pop() || "";
                for (const line of lines) {
                    if (!line) continue;
                    let event;
                    try {
                        event = JSON.parse(line);
                    } catch (_) {
                        continue;
                    }
                    if (event.type === "sources") {
                        assistantMessage.sources = event.sources || [];
                        renderMessages();
                    } else if (event.type === "token") {
                        assistantMessage.content += event.text || "";
                        renderMessages();
                    } else if (event.type === "error") {
                        assistantMessage.content = event.message || "Unable to answer right now.";
                        renderMessages();
                    }
                }
            }
        } catch (error) {
            if (error.name !== "AbortError" && !assistantMessage.content) {
                assistantMessage.content = "Unable to answer right now.";
            }
        } finally {
            activeRequest = null;
            currentStreamingMessage = null;
            sendButton.hidden = false;
            stopButton.hidden = true;
            safeStorageSet();
            renderMessages();
        }
    }

    chatForm.addEventListener("submit", event => {
        event.preventDefault();
        const question = questionInput.value;
        if (question.trim()) {
            questionInput.value = "";
            questionInput.style.height = "auto";
            sendQuestion(question);
        }
    });

    questionInput.addEventListener("keydown", event => {
        if (event.key === "Enter" && !event.shiftKey) {
            event.preventDefault();
            chatForm.requestSubmit();
        }
    });

    questionInput.addEventListener("input", () => {
        questionInput.style.height = "auto";
        questionInput.style.height = Math.min(questionInput.scrollHeight, 160) + "px";
    });

    stopButton.addEventListener("click", () => {
        if (activeRequest) activeRequest.abort();
    });

    document.getElementById("newChat").addEventListener("click", () => {
        createChat("New chat");
        questionInput.focus();
    });

    document.getElementById("deleteAllChats").addEventListener("click", () => {
        if (!confirm("Delete all chats?")) return;
        chats = [];
        activeChatId = null;
        safeStorageSet();
        renderAll();
    });

    document.getElementById("clearCurrentChat").addEventListener("click", () => {
        const chat = getActiveChat();
        if (!chat) return;
        if (!confirm("Clear the current chat?")) return;
        chat.messages = [];
        safeStorageSet();
        renderAll();
    });

    document.getElementById("closePdf").addEventListener("click", () => {
        pdfPanel.hidden = true;
        pdfFrame.removeAttribute("src");
    });

    documentSearch.addEventListener("input", () => {
        renderDocuments(documentSearch.value);
    });

    document.getElementById("sidebarToggle").addEventListener("click", () => {
        appShell.classList.toggle("sidebar-collapsed");
    });

    document.getElementById("mobileSidebarToggle").addEventListener("click", () => {
        sidebar.classList.toggle("mobile-open");
    });

    document.getElementById("themeToggle").addEventListener("click", () => {
        const root = document.documentElement;
        const next = root.dataset.theme === "dark" ? "light" : "dark";
        root.dataset.theme = next;
        try { localStorage.setItem(THEME_KEY, next); } catch (_) {}
    });

    document.querySelectorAll(".example-question").forEach(button => {
        button.addEventListener("click", () => {
            questionInput.value = button.textContent;
            chatForm.requestSubmit();
        });
    });

    try {
        const savedTheme = localStorage.getItem(THEME_KEY);
        if (savedTheme === "dark") document.documentElement.dataset.theme = "dark";
    } catch (_) {}

    chats = safeStorageGet();
    activeChatId = chats[0] ? chats[0].id : null;
    renderAll();
    loadDocuments();
})();
