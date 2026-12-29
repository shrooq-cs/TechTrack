// قائمة الجوال
const menu = document.querySelector(".menu");
if (menu) {
  menu.addEventListener("click", () => {
    const open = document.getElementById("nav").classList.toggle("open");
    menu.setAttribute("aria-expanded", open);
  });
}

// تأكيد قبل الحذف
document.querySelectorAll("form[data-confirm]").forEach((form) => {
  form.addEventListener("submit", (event) => {
    if (!confirm(form.dataset.confirm)) event.preventDefault();
  });
});

// الفلترة تشتغل مباشرة عند تغيير القائمة
document.querySelectorAll("select[data-autosubmit]").forEach((select) => {
  select.addEventListener("change", () => select.form.submit());
});

// نسخ رقم المتابعة
document.querySelectorAll("[data-copy]").forEach((button) => {
  button.addEventListener("click", async () => {
    const box = document.getElementById(button.dataset.copy);
    try {
      await navigator.clipboard.writeText(box.textContent);
      button.textContent = button.dataset.done;
    } catch {
      getSelection().selectAllChildren(box); // نحدد الرقم عشان ينسخه بيده
    }
  });
});

// بحث سريع داخل الصفحة
const FOLD = (v) => v.toLowerCase().replace(/[أإآ]/g, "ا").replace(/ة/g, "ه").replace(/ى/g, "ي");
document.addEventListener("input", (event) => {
  if (!event.target.matches("[data-find]")) return;
  const words = FOLD(event.target.value.trim());
  document.querySelectorAll("[data-item]").forEach((item) => { item.hidden = !FOLD(item.textContent).includes(words); });
});
