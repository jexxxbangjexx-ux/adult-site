document.addEventListener("DOMContentLoaded", () => {
    const html = document.documentElement;
    const toggleBtn = document.getElementById("theme-toggle");
    
    // Ambil tema dari localStorage
    const savedTheme = localStorage.getItem("luxe-theme") || "dark";
    html.setAttribute("data-theme", savedTheme);
    updateButtonText(savedTheme);

    if (toggleBtn) {
        toggleBtn.addEventListener("click", () => {
            const current = html.getAttribute("data-theme");
            const next = current === "light" ? "dark" : "light";
            html.setAttribute("data-theme", next);
            localStorage.setItem("luxe-theme", next);
            updateButtonText(next);
        });
    }

    function updateButtonText(theme) {
        if (!toggleBtn) return;
        const span = toggleBtn.querySelector("span");
        if (span) span.innerText = theme === "light" ? "Dark Mode" : "Light Mode";
    }
});
