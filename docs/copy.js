// Puts a Copy button next to each example. Without this, a click selects the example.
const message = document.createElement("p");
message.className = "hidden";
message.setAttribute("role", "status");
document.body.append(message);

for (const code of document.querySelectorAll(".commands td:last-child code")) {
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = "Copy";
  button.setAttribute("aria-label", `Copy ${code.textContent}`);
  button.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(code.textContent);
      button.textContent = "Copied";
      message.textContent = `Copied ${code.textContent}`;
    } catch {
      getSelection().selectAllChildren(code);
      message.textContent = "The browser refused to copy. The example is selected: copy it from there.";
    }
    setTimeout(() => {
      button.textContent = "Copy";
      message.textContent = "";
    }, 3000);
  });
  const example = document.createElement("div");
  example.className = "example";
  code.replaceWith(example);
  example.append(code, button);
}
