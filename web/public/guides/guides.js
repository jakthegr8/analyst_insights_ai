// The guides name no address. A page that the application serves shows its own.
const texts = document.createTreeWalker(document.querySelector('main'), NodeFilter.SHOW_TEXT);
while (texts.nextNode()) {
  const text = texts.currentNode;
  text.data = text.data.replaceAll('https://<your application>', location.origin);
}
