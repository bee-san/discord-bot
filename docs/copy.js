// Puts a Copy button next to each example. Without this, a click selects the example.
const status = document.createElement("p");
status.className = "hidden";
status.setAttribute("role", "status");
document.body.append(status);

for (const code of document.querySelectorAll(".commands td:last-child code")) {
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = "Copy";
  button.setAttribute("aria-label", `Copy ${code.textContent}`);
  button.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(code.textContent);
      button.textContent = "Copied";
      status.textContent = `Copied ${code.textContent}`;
    } catch {
      getSelection().selectAllChildren(code);
      status.textContent = "The browser refused to copy. The example is selected: copy it from there.";
    }
    setTimeout(() => {
      button.textContent = "Copy";
      status.textContent = "";
    }, 3000);
  });
  const example = document.createElement("div");
  example.className = "example";
  code.replaceWith(example);
  example.append(code, button);
}
