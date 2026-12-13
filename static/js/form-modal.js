(() => {
    const dialog = document.getElementById('app-form-dialog');
    const frame = document.getElementById('app-form-frame');
    const title = document.getElementById('app-form-title');
    const closeButton = document.getElementById('app-form-close');

    if (!dialog || !frame || !title || !closeButton) return;

    const formPathPattern = /\/(?:nuevo|nueva|editar|registrar|actualizar|validar)(?:-|\/)|\/(?:actividades|evidencias)\/\d+\/?$|\/delegado\/compromisos\/\d+\/?$/i;
    const normalizePath = (path) => path.replace(/\/+$/, '') || '/';
    let sourcePath = '';
    let hasLoadedForm = false;

    const closeDialog = (refresh = false) => {
        if (dialog.open) dialog.close();
        frame.style.visibility = 'hidden';
        frame.src = 'about:blank';
        hasLoadedForm = false;
        if (refresh) window.location.reload();
    };

    document.addEventListener('click', (event) => {
        const link = event.target.closest('a[href]');
        if (!link || event.defaultPrevented || event.button !== 0) return;
        if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || link.target === '_blank' || link.hasAttribute('download')) return;

        let destination;
        try {
            destination = new URL(link.href, window.location.href);
        } catch {
            return;
        }
        if (destination.origin !== window.location.origin || !formPathPattern.test(destination.pathname)) return;

        event.preventDefault();
        sourcePath = normalizePath(destination.pathname);
        hasLoadedForm = false;
        title.textContent = link.dataset.modalTitle || link.textContent.trim() || 'Formulario';
        frame.title = title.textContent;
        destination.searchParams.set('modal', '1');
        frame.style.visibility = 'hidden';
        frame.src = destination.href;
        dialog.showModal();
        closeButton.focus();
    });

    frame.addEventListener('load', () => {
        try {
            if (frame.contentWindow.location.href === 'about:blank') return;
            frame.style.visibility = 'hidden';
            const frameDocument = frame.contentDocument;
            if (frameDocument?.body) {
                frameDocument.body.classList.add('modal-form-view');
                frameDocument.addEventListener('submit', (event) => {
                    const target = event.target.getAttribute('target');
                    if (!target || target === '_self') frame.style.visibility = 'hidden';
                }, true);
                frameDocument.addEventListener('click', (event) => {
                    const link = event.target.closest('a[href]');
                    if (!link || link.target === '_blank' || link.hasAttribute('download')) return;
                    const destination = new URL(link.href, frameDocument.location.href);
                    if (destination.origin === frameDocument.location.origin
                        && destination.pathname !== frameDocument.location.pathname) {
                        frame.style.visibility = 'hidden';
                    }
                }, true);
                if (!frameDocument.getElementById('modal-form-view-styles')) {
                    const style = frameDocument.createElement('style');
                    style.id = 'modal-form-view-styles';
                    style.textContent = `
                        body.modal-form-view { padding: 0 !important; }
                        body.modal-form-view aside,
                        body.modal-form-view .sidebar {
                            display: none !important;
                        }
                        body.modal-form-view .form-header,
                        body.modal-form-view header.mt-5.mb-7,
                        body.modal-form-view main > header {
                            display: none !important;
                        }
                        body.modal-form-view .form-card,
                        body.modal-form-view main.form-card {
                            max-width: none !important;
                            width: 100% !important;
                            margin: 0 !important;
                            border: 0 !important;
                            border-radius: 0 !important;
                            box-shadow: none !important;
                        }
                        body.modal-form-view .form-body { padding: 1.5rem; }
                    `;
                    frameDocument.head.appendChild(style);
                }
            }
        } catch {
            closeDialog();
            return;
        }

        if (!hasLoadedForm) {
            hasLoadedForm = true;
            if (normalizePath(frame.contentWindow.location.pathname) !== sourcePath) {
                closeDialog(true);
            } else {
                frame.style.visibility = '';
            }
            return;
        }
        try {
            const currentPath = normalizePath(frame.contentWindow.location.pathname);
            if (currentPath !== sourcePath) {
                closeDialog(true);
            } else {
                frame.style.visibility = '';
            }
        } catch {
            closeDialog();
        }
    });

    closeButton.addEventListener('click', () => closeDialog());
    dialog.addEventListener('click', (event) => {
        if (event.target === dialog) closeDialog();
    });
    dialog.addEventListener('cancel', (event) => {
        event.preventDefault();
        closeDialog();
    });
})();
