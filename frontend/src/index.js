import React from 'react';
import ReactDOM from 'react-dom/client';
import './index.css';
import App from './App';

// React 19 devtools fix: prevent DataCloneError when profiling components with DOM refs/complex objects
function wrapMeasure(target) {
  if (!target || typeof target.measure !== 'function') return;
  const orig = target.measure;
  target.measure = function (name, startOrMeasureOptions, endMark) {
    try {
      return orig.apply(this, arguments);
    } catch (err) {
      try {
        if (startOrMeasureOptions && typeof startOrMeasureOptions === 'object') {
          const { detail, ...safe } = startOrMeasureOptions;
          return orig.call(this, name, safe, endMark);
        }
        return orig.call(this, name);
      } catch (_) {
        return undefined;
      }
    }
  };
}
if (typeof window !== 'undefined') {
  if (window.Performance && window.Performance.prototype) wrapMeasure(window.Performance.prototype);
  if (window.performance) wrapMeasure(window.performance);
}

const root = ReactDOM.createRoot(document.getElementById('root'));
root.render(
  <React.StrictMode>
    <App />
  </React.StrictMode>
);
