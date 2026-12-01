"use strict";
window.SampleCraftSession = (() => {
  let cached;
  async function session() {
    if (!cached) cached = fetch("/api/session").then(async (response) => {
      if (response.status === 404 || response.status === 401) return null;
      if (!response.ok) throw Error("无法确认当前会话");
      return response.json();
    }).catch((error) => { cached = undefined; throw error; });
    return cached;
  }
  async function send(path, value, options={}) {
    const method = value === undefined ? "GET" : "POST";
    const headers = {"Content-Type":"application/json", "X-SampleCraft":"1"};
    if (method === "POST" && path !== "/api/login") {
      const identity = await session();
      if (identity) headers["X-CSRF-Token"] = identity.csrf;
    }
    const context = new URLSearchParams(location.search).get("project");
    if (context) {
      const target = new URL(path,location.origin);
      target.searchParams.set("project", context);
      path = target.pathname + target.search;
    }
    const response = await fetch(path,{method,headers,body:value === undefined ? undefined : JSON.stringify(value),keepalive:options.keepalive===true});
    const result = await response.json();
    if (!response.ok) {
      if (response.status === 401) cached = undefined;
      throw Error(result.error || "请求失败");
    }
    if (path.startsWith("/api/login") || path.startsWith("/api/logout")) cached = undefined;
    return result;
  }
  function proposal(path, diagnosis=false) {
    const container = document.createElement("div");
    const control = document.createElement("button");
    control.type = "button";
    control.textContent = "请求本机 AI 提案";
    const output = document.createElement("pre");
    output.hidden = true;
    output.setAttribute("aria-live","polite");
    control.onclick = async () => {
      control.disabled = true;
      output.hidden = false;
      output.textContent = "检查模型配置…";
      try {
        const {configuration: config} = await send("/api/model-config");
        if (!config) throw Error("本机模型尚未配置");
        if (!confirm(`使用 ${config.provider} · ${config.model} (${config.mode}) 生成提案？`)) {
          output.textContent = "已取消";
          return;
        }
        const referenceReviewed = diagnosis && confirm("你已按原图独立复核导入的参考答案及证据位置？取消表示尚未复核。");
        output.textContent = "生成提案中…";
        const result = await send(path,{confirmation:config.mode === "mock" ? "CONFIRM_MOCK" : "CONFIRM_LIVE_MODEL",
          reference_reviewed: referenceReviewed});
        output.textContent = JSON.stringify(result,null,2);
      } catch (error) { output.textContent = error.message; }
      finally { control.disabled = false; }
    };
    container.append(control,output);
    return container;
  }
  return {session,send,proposal};
})();
