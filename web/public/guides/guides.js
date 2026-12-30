// The guides name no address. A page that the application serves shows its own.
const texts = document.createTreeWalker(document.querySelector('main'), NodeFilter.SHOW_TEXT);
while (texts.nextNode()) {
  const text = texts.currentNode;
  text.data = text.data.replaceAll('https://<your application>', location.origin);
}

// Only this script can copy, so only it adds the buttons.
for (const code of document.querySelectorAll('main pre')) {
  const said = document.createElement('span');
  said.setAttribute('role', 'status');
  const button = document.createElement('button');
  button.type = 'button';
  button.textContent = 'Copy';
  const bar = document.createElement('div');
  bar.className = 'copy';
  bar.append(said, button);
  code.before(bar);
  let timer;
  button.addEventListener('click', async () => {
    clearTimeout(timer);
    said.textContent = '';
    try {
      // The browser gives no clipboard to a page without https.
      await navigator.clipboard.writeText(code.textContent);
      said.textContent = 'Copied';
      timer = setTimeout(() => (said.textContent = ''), 3000);
    } catch {
      said.textContent = 'Not copied. Select the text and copy it.';
    }
  });
}
