// paneDock.js: a pane dock's two browser parts the C# side cannot reach (Components/PaneDock): the pointer captured
// while the line between two panes is dragged (its moves reach the line even outside it), and a pane's box on the
// screen.

/** The pointer captured by an element: its moves and its release come to it until it lets go. */
export function capture(element, pointerId) {
  try {
    element.setPointerCapture(pointerId);
  } catch {
    /* the pointer is gone already */
  }
}

/** An element's box on the screen (a pane's: where the line between two stacked panes is dragged). */
export function rect(element) {
  const r = element.getBoundingClientRect();
  return { left: r.left, top: r.top, width: r.width, height: r.height };
}
