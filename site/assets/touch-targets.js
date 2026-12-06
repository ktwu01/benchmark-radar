// Dense runs cannot carry one independent 44px SVG rectangle per marker: those
// rectangles overlap and the last one in paint order hides its neighbours. A
// chart-level resolver gives every tap a 22px acquisition radius, then assigns an
// overlap to the geometrically nearest visible mark instead of DOM paint order.
// Shared by Benchmark Frontier (app.js) and the /bfe/ chart (bfe.js).
export function enableNearestTouchTargets(svg, pointSelector, anchorSelector, radius = 22) {
  svg.addEventListener("click", (event) => {
    // Keyboard activation dispatches a detail-0 click from the focused group and
    // must keep that explicit target. Pointer-generated clicks are resolved by
    // geometry even when their painted DOM target is a different overlapping mark.
    if (event.detail === 0) return;
    let nearest = null;
    let nearestDistance = Infinity;
    svg.querySelectorAll(pointSelector).forEach((group) => {
      const box = (group.querySelector(anchorSelector) || group).getBoundingClientRect();
      const distance = Math.hypot(
        event.clientX - (box.left + box.right) / 2,
        event.clientY - (box.top + box.bottom) / 2,
      );
      if (distance < nearestDistance) {
        nearest = group;
        nearestDistance = distance;
      }
    });
    const direct = event.target.closest(pointSelector);
    if (nearest && nearestDistance <= radius && nearest !== direct) {
      event.preventDefault();
      event.stopPropagation();
      nearest.dispatchEvent(new MouseEvent("click", { bubbles: true }));
    }
  }, true);
}
