document.querySelectorAll("button[data-mumble-copy]").forEach((button) => {
    button.addEventListener("click", async () => {
        const source = document.getElementById(button.dataset.mumbleCopy);
        const status = document.getElementById(button.dataset.mumbleStatus);
        status.textContent = "";

        try {
            await navigator.clipboard.writeText(source.textContent);
            status.textContent = status.dataset.success;
            return;
        } catch {
            // Select the value so it can also be copied on pages served over HTTP.
        }

        const selection = window.getSelection();
        const range = document.createRange();
        range.selectNodeContents(source);
        selection.removeAllRanges();
        selection.addRange(range);

        try {
            if (document.execCommand("copy")) {
                selection.removeAllRanges();
                status.textContent = status.dataset.success;
                return;
            }
        } catch {
            // Leave the value selected for manual copying.
        }
        status.textContent = status.dataset.error;
    });
});
