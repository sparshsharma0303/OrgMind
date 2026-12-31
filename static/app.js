(function () {
    "use strict";

    const STORAGE_KEY = "orgmind-chats-v1";
    const THEME_KEY = "orgmind-theme";
    let chats = [];
    let activeChatId = null;
    let documents = [];
    let activeRequest = null;
    let openMenu = null;

    const chatList = document.getElementById("chatList");
    const pinnedChatList = document.getElementById("pinnedChatList");
    const archivedChatList = document.getElementById("archivedChatList");
    const chatSearch = document.getElementById("chatSearch");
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
            const parsed = JSON.parse(localStorage.getItem(STORAGE_KEY) || "[]");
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
            messages: [],
            pinned: false,
            archived: false,
            unread: false
        };
        chats.unshift(chat);
        activeChatId = chat.id;
        safeStorageSet();
        renderAll();
        return chat;
    }

    function closeMenu() {
        if (openMenu) openMenu.remove();
        openMenu = null;
    }

    function copyText(text) {
        if (navigator.clipboard && window.isSecureContext) {
            navigator.clipboard.writeText(text).catch(() => {});
        } else {
            const area = document.createElement("textarea");
            area.value = text;
            document.body.appendChild(area);
            area.select();
            try { document.execCommand("copy"); } catch (_) {}
            area.remove();
        }
    }

    function openChatMenu(button, chat) {
        closeMenu();
        const menu = document.createElement("div");
        menu.className = "chat-menu";

        const items = [
            [chat.pinned ? "Unpin" : "Pin", () => {
                chat.pinned = !chat.pinned;
                safeStorageSet();
                renderChatList();
            }],
            ["Rename", () => {
                const title = prompt("Rename chat", chat.title);
                if (title && title.trim()) {
                    chat.title = title.trim();
                    safeStorageSet();
                    renderChatList();
                }
            }],
            ["Copy link", () => {
                copyText(location.origin + "/#chat/" + encodeURIComponent(chat.id));
            }],
            ["Mark as unread", () => {
                chat.unread = true;
                safeStorageSet();
                renderChatList();
            }],
            [chat.archived ? "Unarchive" : "Move to Archive", () => {
                chat.archived = !chat.archived;
                if (activeChatId === chat.id && chat.archived) activeChatId = null;
                safeStorageSet();
                renderAll();
            }],
            ["Delete", () => {
                if (!confirm("Delete this chat?")) return;
                chats = chats.filter(candidate => candidate.id !== chat.id);
                if (activeChatId === chat.id) activeChatId = chats.find(item => !item.archived)?.id || null;
                safeStorageSet();
                renderAll();
            }]
        ];

        items.forEach(([label, handler], index) => {
            const item = document.createElement("button");
            item.type = "button";
            item.textContent = label;
            if (label === "Delete") item.className = "delete-menu-item";
            item.addEventListener("click", () => {
                closeMenu();
                handler();
            });
            menu.appendChild(item);
        });

        document.body.appendChild(menu);
        const rect = button.getBoundingClientRect();
        const margin = 8;
        const menuWidth = 180;
        const menuHeight = menu.offsetHeight;

        let left = rect.right + 4;
        if (left + menuWidth > window.innerWidth - margin) {
            left = rect.left - menuWidth - 4;
        }
        left = Math.max(margin, Math.min(left, window.innerWidth - menuWidth - margin));

        let top = rect.bottom + 4;
        if (top + menuHeight + margin > window.innerHeight) {
            top = rect.top - menuHeight - 4;
        }
        top = Math.max(margin, Math.min(top, window.innerHeight - menuHeight - margin));

        menu.style.left = left + "px";
        menu.style.top = top + "px";
        openMenu = menu;
    }

    function chatMatches(chat, query) {
        if (!query) return true;
        if ((chat.title || "").toLowerCase().includes(query)) return true;
        return (chat.messages || []).some(message =>
            (message.content || "").toLowerCase().includes(query)
        );
    }

    function renderChatList() {
        pinnedChatList.replaceChildren();
        chatList.replaceChildren();
        archivedChatList.replaceChildren();
        const query = (chatSearch.value || "").toLowerCase().trim();

        const active = chats.filter(chat =>
            !chat.archived && chatMatches(chat, query)
        );
        active.filter(chat => chat.pinned).forEach(chat => {
            pinnedChatList.appendChild(createChatRow(chat));
        });
        document.getElementById("pinnedHeading").classList.toggle(
            "hidden",
            chats.filter(chat => chat.pinned && !chat.archived).length === 0
        );
        active.filter(chat => !chat.pinned).forEach(chat => {
            chatList.appendChild(createChatRow(chat));
        });
        chats.filter(chat =>
            chat.archived && chatMatches(chat, query)
        ).forEach(chat => {
            archivedChatList.appendChild(createChatRow(chat));
        });
    }

    function createChatRow(chat) {
        const row = document.createElement("div");
        row.className = "chat-item" + (chat.id === activeChatId ? " active" : "");

        if (chat.unread) {
            const dot = document.createElement("span");
            dot.className = "unread-dot";
            row.appendChild(dot);
        }

        const title = document.createElement("button");
        title.type = "button";
        title.className = "chat-title";
        title.textContent = chat.title;
        title.addEventListener("click", () => {
            activeChatId = chat.id;
            chat.unread = false;
            history.replaceState(null, "", "#chat/" + chat.id);
            safeStorageSet();
            renderAll();
        });

        const menuButton = document.createElement("button");
        menuButton.type = "button";
        menuButton.className = "chat-more";
        menuButton.textContent = "⋯";
        menuButton.setAttribute("aria-label", "Chat menu");
        menuButton.addEventListener("click", event => {
            event.stopPropagation();
            openChatMenu(menuButton, chat);
        });

        row.append(title, menuButton);
        return row;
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
        appShell.classList.add("pdf-open");
    }

    function renderMarkdown(container, markdown) {
        if (typeof marked === "undefined" || typeof DOMPurify === "undefined") {
            container.textContent = markdown;
            return;
        }

        marked.setOptions({ breaks: true, gfm: true });
        const rawHtml = marked.parse(markdown || "");
        container.innerHTML = DOMPurify.sanitize(rawHtml, {
            ALLOWED_URI_REGEXP: /^(?:(?:https?:)|(?:mailto:)|(?:#))/i,
            FORBID_TAGS: ["img", "a", "form", "style"]
        });
        transformCitationText(container);
    }

    function transformCitationText(root) {
        const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
        const nodes = [];
        while (walker.nextNode()) nodes.push(walker.currentNode);

        nodes.forEach(node => {
            const text = node.nodeValue;
            if (!text) return;
            const citationPattern = /(?:【[^【】]+?,\s*p\.\s*\d+】|\[[^\[\]]+?,\s*p\.\s*\d+\])/g;
            if (!citationPattern.test(text)) return;
            const fragment = document.createDocumentFragment();
            let lastIndex = 0;
            text.replace(citationPattern, (citation, offset) => {
                fragment.append(document.createTextNode(text.slice(lastIndex, offset)));
                const chip = document.createElement("span");
                chip.className = "citation-chip";
                chip.textContent = citation;
                fragment.appendChild(chip);
                lastIndex = offset + citation.length;
                return citation;
            });
            fragment.append(document.createTextNode(text.slice(lastIndex)));
            node.replaceWith(fragment);
        });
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
            button.addEventListener("click", () => openDocument(docName, source.filename, page));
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
                const content = document.createElement("div");
                content.className = "assistant-content markdown";
                renderMarkdown(content, message.content);
                row.appendChild(content);
                renderSources(row, message.sources);
                const actions = document.createElement("div");
                actions.className = "assistant-actions";
                const copy = document.createElement("button");
                copy.type = "button";
                copy.className = "copy-button";
                copy.textContent = "Copy";
                copy.addEventListener("click", () => copyText(message.content));
                actions.appendChild(copy);
                row.appendChild(actions);
            }
            messagesEl.appendChild(row);
        });
        document.getElementById("chatArea").scrollTop =
            document.getElementById("chatArea").scrollHeight;
    }

    function renderAll() {
        const chat = getActiveChat();
        const newChatButton = document.getElementById("newChat");
        newChatButton.classList.toggle(
            "is-empty",
            Boolean(chat && chat.title === "New chat" && chat.messages.length === 0)
        );
        renderChatList();
        renderMessages();
    }

    function renderDocuments(filter) {
    documentList.replaceChildren();
    const query = (filter || "").trim().toLowerCase();
    documents
        .filter(doc => doc.doc_name.toLowerCase().includes(query))
        .forEach(doc => {
            const link = document.createElement("a");
            link.className = "document-item";
            link.textContent = doc.doc_name;
            link.title = doc.doc_name;
            link.href = "/docs/" + encodeURIComponent(doc.filename);
            link.target = "_blank";
            link.rel = "noopener noreferrer";
            documentList.appendChild(link);
        });
        if (count === 0) {
            const empty = document.createElement("div");
            empty.className = "document-empty";
            empty.textContent = query ? "No matching documents" : "No documents found";
            documentList.appendChild(empty);
        }
    }

    async function loadDocuments() {
        try {
            const response = await fetch("/api/documents", { cache: "no-store" });
            if (!response.ok) throw new Error("Document request failed");
            const data = await response.json();
            if (!Array.isArray(data)) throw new Error("Invalid document response");
            documents = data;
            if (documents.length === 0) {
                documentList.replaceChildren();
                const empty = document.createElement("div");
                empty.className = "document-empty";
                empty.textContent = "No documents found";
                documentList.appendChild(empty);
                return;
            }
            renderDocuments(documentSearch.value);
        } catch (_) {
            documents = [];
            documentList.replaceChildren();
            const empty = document.createElement("div");
            empty.className = "document-empty";
            empty.textContent = "Unable to load documents";
            documentList.appendChild(empty);
        }
    }

    function historyForRequest(chat) {
        return (chat.messages || [])
            .filter(message => message.role === "user" || message.role === "assistant")
            .slice(-6)
            .map(message => ({ role: message.role, content: message.content }));
    }

    async function sendQuestion(question) {
        question = question.trim();
        if (!question || activeRequest) return;
        let chat = getActiveChat();
        if (!chat || chat.archived) chat = createChat(question);
        if (chat.title === "New chat") chat.title = question.slice(0, 80);

        chat.messages.push({ role: "user", content: question });
        chat.messages.push({ role: "assistant", content: "", sources: [] });
        chat.unread = false;
        safeStorageSet();
        renderAll();

        const assistantMessage = chat.messages[chat.messages.length - 1];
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
                const error = await response.json().catch(() => null);
                assistantMessage.content = error && error.error
                    ? error.error
                    : "Unable to answer right now.";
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
                lines.forEach(line => {
                    if (!line) return;
                    let event;
                    try { event = JSON.parse(line); } catch (_) { return; }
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
                });
            }
        } catch (error) {
            if (error.name !== "AbortError" && !assistantMessage.content) {
                assistantMessage.content = "Unable to answer right now.";
            }
        } finally {
            activeRequest = null;
            sendButton.hidden = false;
            stopButton.hidden = true;
            safeStorageSet();
            renderMessages();
        }
    }

    chatForm.onsubmit = event => {
        event.preventDefault();
        const question = questionInput.value;
        if (question.trim()) {
            questionInput.value = "";
            questionInput.style.height = "auto";
            sendQuestion(question);
        }
    };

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

    document.getElementById("clearCurrentChat").addEventListener("click", () => {
        const chat = getActiveChat();
        if (!chat || !confirm("Clear the current chat?")) return;
        chat.messages = [];
        safeStorageSet();
        renderAll();
    });

    document.getElementById("deleteAllChats").addEventListener("click", () => {
        if (!confirm("Delete all chats?")) return;
        chats = [];
        activeChatId = null;
        safeStorageSet();
        renderAll();
    });

    document.getElementById("closePdf").addEventListener("click", () => {
        pdfPanel.hidden = true;
        pdfFrame.removeAttribute("src");
        appShell.classList.remove("pdf-open");
    });

    chatSearch.addEventListener("input", renderChatList);
    documentSearch.addEventListener("input", () => renderDocuments(documentSearch.value));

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

    document.addEventListener("click", event => {
        if (openMenu && !openMenu.contains(event.target)) closeMenu();
    });

    document.addEventListener("keydown", event => {
        if (event.key === "Escape") closeMenu();
    });

    document.addEventListener("scroll", closeMenu, true);
    window.addEventListener("resize", closeMenu);

    function openLinkHash() {
        const match = location.hash.match(/^#chat\/(.+)$/);
        if (!match) return;
        const id = decodeURIComponent(match[1]);
        const chat = chats.find(candidate => candidate.id === id);
        if (chat) {
            activeChatId = id;
            chat.unread = false;
            safeStorageSet();
            renderAll();
        }
    }

    window.addEventListener("hashchange", openLinkHash);

    try {
        const savedTheme = localStorage.getItem(THEME_KEY);
        if (savedTheme === "dark") document.documentElement.dataset.theme = "dark";
    } catch (_) {}

    chats = safeStorageGet();
    activeChatId = chats.find(chat => !chat.archived)?.id || null;
    openLinkHash();
    renderAll();
    loadDocuments();
})();
