// يربط المساعد بالنسخة الكاملة
{
  const { lang, csrf, face, info, ask, smart } = document.currentScript.dataset;
  let links = {};
  TechBot.start({
    face, lang: () => lang, inside: () => true, smart: () => !!smart,
    link: (tag) => links[tag] || "#",
    data: async () => {
      const reply = await fetch(info);
      if (!reply.ok) throw new Error("data");
      const data = await reply.json();
      links = data.links;
      return data;
    },
    ask: async (messages, onText, signal) => {
      const body = new FormData();
      body.append("csrf", csrf); body.append("messages", JSON.stringify(messages));
      const reply = await fetch(ask, { method: "POST", body, signal });
      if (!reply.ok) throw { code: reply.status === 429 ? "rate_limited" : "unavailable" };
      return (await reply.json()).text;
    },
  });
}
// عند الخروج نمسح المحادثة من المتصفح
document.querySelector('form[action$="/logout"]')?.addEventListener("submit", () => { try { sessionStorage.clear(); } catch {} });
