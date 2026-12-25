/* EduRAG 交互测试台：零依赖原生 JS，调用算法端 /api/query、/api/stream、/api/history */
(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const el = {
    apiBase: $("apiBase"),
    healthDot: $("healthDot"),
    sessionId: $("sessionId"),
    newSession: $("newSession"),
    loadHistory: $("loadHistory"),
    clearHistory: $("clearHistory"),
    historyList: $("historyList"),
    sourceFilter: $("sourceFilter"),
    streamToggle: $("streamToggle"),
    messages: $("messages"),
    emptyHint: $("emptyHint"),
    askForm: $("askForm"),
    question: $("question"),
    sendBtn: $("sendBtn"),
  };

  const state = {
    apiBase: (localStorage.getItem("edurag_api_base") || "http://127.0.0.1:8001").replace(/\/+$/, ""),
    sending: false,
  };

  el.apiBase.value = state.apiBase;
  el.sessionId.value = localStorage.getItem("edurag_session_id") || genSessionId();
  localStorage.setItem("edurag_session_id", el.sessionId.value);

  function genSessionId() {
    if (window.crypto && crypto.randomUUID) return crypto.randomUUID();
    return "s-" + Date.now().toString(36) + "-" + Math.random().toString(36).slice(2, 10);
  }

  function genRequestId() {
    if (window.crypto && crypto.getRandomValues) {
      const arr = new Uint8Array(8);
      crypto.getRandomValues(arr);
      return Array.from(arr, (b) => b.toString(16).padStart(2, "0")).join("");
    }
    return Math.random().toString(16).slice(2, 18);
  }

  function escapeHtml(text) {
    return String(text)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatAnswer(text) {
    // 先转义 HTML，再只处理 **加粗**；换行由 white-space: pre-wrap 处理
    return escapeHtml(text || "").replace(/\*\*([^*\n]+)\*\*/g, "<strong>$1</strong>");
  }

  function setBusy(busy) {
    state.sending = busy;
    el.sendBtn.disabled = busy;
    el.sendBtn.textContent = busy ? "生成中…" : "发送";
  }

  function scrollToBottom() {
    el.messages.scrollTop = el.messages.scrollHeight;
  }

  function hideEmptyHint() {
    if (el.emptyHint && el.emptyHint.parentNode) el.emptyHint.remove();
  }

  function clearMessages() {
    el.messages.innerHTML = "";
    const div = document.createElement("div");
    div.className = "empty";
    div.id = "emptyHint";
    div.innerHTML =
      '<div class="empty-icon">💬</div><p>输入问题开始测试，例如：' +
      '<button type="button" class="example" data-q="AI学科的课程内容是什么">AI学科的课程内容是什么</button></p>';
    el.messages.appendChild(div);
    el.emptyHint = div;
    bindExampleButtons();
  }

  function addMessage(role, text) {
    hideEmptyHint();
    const wrap = document.createElement("div");
    wrap.className = "msg " + role;
    const label = document.createElement("div");
    label.className = "msg-label";
    label.textContent = role === "user" ? "你" : "EduRAG";
    const bubble = document.createElement("div");
    bubble.className = "bubble";
    if (role === "user") {
      bubble.textContent = text;
    } else {
      bubble.innerHTML = formatAnswer(text);
    }
    wrap.appendChild(label);
    wrap.appendChild(bubble);
    el.messages.appendChild(wrap);
    scrollToBottom();
    return { wrap, bubble };
  }

  function addAssistantShell() {
    hideEmptyHint();
    const wrap = document.createElement("div");
    wrap.className = "msg assistant";
    wrap.innerHTML =
      '<div class="msg-label">EduRAG</div>' +
      '<div class="bubble"></div>' +
      '<div class="meta hidden">' +
      '  <div class="meta-row">' +
      '    <span class="badge source"></span>' +
      '    <span class="meta-time"></span>' +
      '    <span class="meta-req"></span>' +
      "  </div>" +
      '  <div class="citations"></div>' +
      '  <details class="timings">' +
      "    <summary>timings</summary>" +
      '    <div class="timings-body"></div>' +
      "  </details>" +
      "</div>";
    el.messages.appendChild(wrap);
    scrollToBottom();
    return wrap;
  }

  function renderMeta(wrap, data, requestId) {
    const meta = wrap.querySelector(".meta");
    const source = data.source || "-";
    const badge = wrap.querySelector(".badge.source");
    badge.className = "badge source " + source;
    badge.textContent = source;

    const time = wrap.querySelector(".meta-time");
    const pt = Number(data.processing_time);
    time.textContent = Number.isFinite(pt) ? pt.toFixed(3) + " s" : "";

    const req = wrap.querySelector(".meta-req");
    req.textContent = requestId ? "request_id: " + requestId : "";

    const citationsBox = wrap.querySelector(".citations");
    citationsBox.innerHTML = "";
    const citations = data.citations || [];
    citations.forEach((c) => {
      const chip = document.createElement("span");
      chip.className = "citation";
      if (c.type === "faq") {
        chip.innerHTML =
          "<b>FAQ #" + escapeHtml(c.faq_id) + "</b> " +
          escapeHtml(c.subject_name || "") +
          " · score " + escapeHtml(Number(c.score).toFixed(4));
      } else {
        const score = c.rerank_score != null ? Number(c.rerank_score).toFixed(4) : "-";
        chip.innerHTML =
          "<b>" + escapeHtml(c.parent_id || "doc") + "</b> " +
          escapeHtml(c.title || c.file_name || "") +
          " · rerank " + escapeHtml(score);
      }
      citationsBox.appendChild(chip);
    });

    const timingsBody = wrap.querySelector(".timings-body");
    timingsBody.innerHTML = "";
    const timings = data.timings || [];
    const maxSec = Math.max(0.0001, ...timings.map((t) => Number(t.seconds) || 0));
    timings.forEach((t) => {
      const row = document.createElement("div");
      row.className = "timing-row";
      const sec = Number(t.seconds) || 0;
      const pct = Math.max(2, Math.min(100, (sec / maxSec) * 100));
      const extra = t.ttft != null ? " · ttft " + Number(t.ttft).toFixed(3) + "s" : "";
      row.innerHTML =
        '<span class="t-name" title="' + escapeHtml(t.name) + '">' + escapeHtml(t.name) + "</span>" +
        '<span class="t-bar"><i style="width:' + pct.toFixed(1) + '%"></i></span>' +
        '<span class="t-val" title="' + escapeHtml(sec.toFixed(4) + "s" + extra) + '">' +
        escapeHtml((sec * 1000).toFixed(1)) + " ms</span>";
      timingsBody.appendChild(row);
    });

    meta.classList.remove("hidden");
  }

  async function apiFetch(path, options) {
    const resp = await fetch(state.apiBase + path, options);
    if (!resp.ok) {
      let detail = "";
      try {
        const text = await resp.text();
        try {
          const json = JSON.parse(text);
          detail = typeof json.detail === "string" ? json.detail : JSON.stringify(json.detail);
        } catch (_) {
          detail = text;
        }
      } catch (_) {
        detail = "";
      }
      throw new Error("HTTP " + resp.status + (detail ? "：" + detail : ""));
    }
    return resp;
  }

  async function askNonStream(payload) {
    const rid = genRequestId();
    const resp = await apiFetch("/api/query", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Request-ID": rid },
      body: JSON.stringify(payload),
    });
    const data = await resp.json();
    const respRid = resp.headers.get("X-Request-ID") || rid;
    return { data, requestId: respRid };
  }

  async function askStream(payload, onStart, onToken, onEnd) {
    const rid = genRequestId();
    const resp = await apiFetch("/api/stream", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Request-ID": rid },
      body: JSON.stringify(payload),
    });
    const respRid = resp.headers.get("X-Request-ID") || rid;
    if (!resp.body) throw new Error("浏览器不支持流式读取");

    const reader = resp.body.getReader();
    const decoder = new TextDecoder("utf-8");
    let buf = "";
    let endData = null;
    let raw = "";
    let started = false;

    const handleEvent = (evt) => {
      if (!started) {
        started = true;
        onStart(evt, respRid);
      }
      if (evt.type === "start") {
        if (evt.session_id && !el.sessionId.value.trim()) {
          el.sessionId.value = evt.session_id;
        }
      } else if (evt.type === "token") {
        raw += evt.token || "";
        onToken(raw, evt.token || "");
      } else if (evt.type === "end") {
        endData = evt;
      }
    };

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += decoder.decode(value, { stream: true });
      let idx;
      while ((idx = buf.indexOf("\n\n")) >= 0) {
        const block = buf.slice(0, idx);
        buf = buf.slice(idx + 2);
        block.split("\n").forEach((line) => {
          if (line.startsWith("data:")) {
            const payloadText = line.slice(5).trim();
            if (payloadText) {
              try {
                handleEvent(JSON.parse(payloadText));
              } catch (err) {
                console.error("解析 SSE 事件失败:", payloadText, err);
              }
            }
          }
        });
      }
    }
    if (!started) throw new Error("未收到任何 SSE 事件");
    if (!endData) throw new Error("流已结束但未收到 end 事件");
    onEnd(raw, endData, respRid);
  }

  async function handleSubmit(event) {
    event.preventDefault();
    if (state.sending) return;
    const query = el.question.value.trim();
    if (!query) return;

    const sid = (el.sessionId.value || "").trim() || genSessionId();
    el.sessionId.value = sid;
    localStorage.setItem("edurag_session_id", sid);
    const sourceFilter = el.sourceFilter.value;
    const payload = { query, session_id: sid };
    if (sourceFilter) payload.source_filter = sourceFilter;

    addMessage("user", query);
    el.question.value = "";
    setBusy(true);

    const assistant = addAssistantShell();
    const bubble = assistant.querySelector(".bubble");
    bubble.textContent = "…";

    try {
      if (el.streamToggle.checked) {
        await askStream(
          payload,
          () => {
            bubble.textContent = "";
          },
          (raw) => {
            bubble.textContent = raw;
            scrollToBottom();
          },
          (raw, endData, respRid) => {
            bubble.innerHTML = formatAnswer(raw);
            renderMeta(assistant, endData, respRid);
            scrollToBottom();
          }
        );
      } else {
        const { data, requestId } = await askNonStream(payload);
        bubble.innerHTML = formatAnswer(data.answer || "");
        renderMeta(assistant, data, requestId);
      }
    } catch (err) {
      assistant.classList.add("error");
      bubble.textContent = "请求失败：" + (err && err.message ? err.message : String(err));
    } finally {
      setBusy(false);
      el.question.focus();
    }
  }

  async function loadHistory() {
    const sid = (el.sessionId.value || "").trim();
    if (!sid) {
      alert("请先填写 session_id");
      return;
    }
    try {
      const resp = await apiFetch("/api/history/" + encodeURIComponent(sid));
      const data = await resp.json();
      const history = data.history || [];
      renderHistoryList(history);
      clearMessages();
      if (!history.length) return;
      const sep = document.createElement("div");
      sep.className = "msg-label";
      sep.style.alignSelf = "center";
      sep.textContent = "历史记录（最近 " + history.length + " 轮）";
      el.messages.appendChild(sep);
      history.forEach((h) => {
        addMessage("user", h.question);
        const a = addMessage("assistant", h.answer);
        a.wrap.querySelector(".msg-label").textContent = "EduRAG · 历史";
      });
      scrollToBottom();
    } catch (err) {
      alert("加载历史失败：" + (err && err.message ? err.message : String(err)));
    }
  }

  function renderHistoryList(history) {
    el.historyList.innerHTML = "";
    if (!history.length) {
      const p = document.createElement("p");
      p.className = "hint";
      p.textContent = "暂无历史";
      el.historyList.appendChild(p);
      return;
    }
    history.forEach((h) => {
      const item = document.createElement("div");
      item.className = "history-item";
      item.title = h.question + "\n" + h.answer;
      item.innerHTML =
        '<div class="hq">Q：' + escapeHtml(h.question) + "</div>" +
        '<div class="ha">A：' + escapeHtml(h.answer) + "</div>";
      item.addEventListener("click", () => {
        el.question.value = h.question;
        el.question.focus();
      });
      el.historyList.appendChild(item);
    });
  }

  async function clearHistory() {
    const sid = (el.sessionId.value || "").trim();
    if (!sid) {
      alert("请先填写 session_id");
      return;
    }
    if (!confirm("确认清空会话 " + sid + " 的历史？")) return;
    try {
      await apiFetch("/api/history/" + encodeURIComponent(sid), { method: "DELETE" });
      el.historyList.innerHTML = "";
      clearMessages();
    } catch (err) {
      alert("清空历史失败：" + (err && err.message ? err.message : String(err)));
    }
  }

  function newSession() {
    el.sessionId.value = genSessionId();
    localStorage.setItem("edurag_session_id", el.sessionId.value);
    el.historyList.innerHTML = "";
    clearMessages();
    el.question.focus();
  }

  async function checkHealth() {
    el.healthDot.className = "dot";
    el.healthDot.title = "健康检查中…";
    try {
      const res = await fetch(state.apiBase + "/health", { cache: "no-store" });
      if (!res.ok) throw new Error("HTTP " + res.status);
      const data = await res.json();
      el.healthDot.className = "dot ok";
      el.healthDot.title = "服务正常：" + (data.service || "algorithm");
    } catch (err) {
      el.healthDot.className = "dot err";
      el.healthDot.title = "连接失败：" + (err && err.message ? err.message : String(err));
    }
  }

  function bindExampleButtons() {
    document.querySelectorAll(".example").forEach((btn) => {
      if (btn.dataset.bound) return;
      btn.dataset.bound = "1";
      btn.addEventListener("click", () => {
        el.question.value = btn.dataset.q || "";
        el.question.focus();
      });
    });
  }

  el.apiBase.addEventListener("change", () => {
    state.apiBase = (el.apiBase.value || "").trim().replace(/\/+$/, "") || "http://127.0.0.1:8001";
    el.apiBase.value = state.apiBase;
    localStorage.setItem("edurag_api_base", state.apiBase);
    checkHealth();
  });

  el.sessionId.addEventListener("change", () => {
    localStorage.setItem("edurag_session_id", el.sessionId.value.trim());
  });

  el.askForm.addEventListener("submit", handleSubmit);
  el.question.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      if (!state.sending) el.askForm.requestSubmit();
    }
  });
  el.newSession.addEventListener("click", newSession);
  el.loadHistory.addEventListener("click", loadHistory);
  el.clearHistory.addEventListener("click", clearHistory);

  // 支持 URL 参数：?q=问题&autorun=1 自动发起一次问答（方便截图/演示）
  const urlParams = new URLSearchParams(window.location.search);
  const autoQuery = urlParams.get("q");
  if (autoQuery) {
    el.question.value = autoQuery;
    if (urlParams.get("autorun") === "1") {
      setTimeout(() => {
        if (!state.sending) el.askForm.requestSubmit();
      }, 200);
    }
  }

  bindExampleButtons();
  checkHealth();
})();
