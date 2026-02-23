// FastAdmin JS
document.addEventListener('DOMContentLoaded', function() {
    // ==================== Dark Mode ====================
    const themeToggle = document.getElementById('themeToggle');
    const themeIcon = document.getElementById('themeIcon');

    function setTheme(theme) {
        document.documentElement.setAttribute('data-bs-theme', theme);
        localStorage.setItem('admin-theme', theme);
        if (themeIcon) {
            themeIcon.className = theme === 'dark' ? 'bi bi-moon-fill' : 'bi bi-sun-fill';
        }
    }

    // Saqlangan temani o'qish
    const savedTheme = localStorage.getItem('admin-theme') || 'light';
    setTheme(savedTheme);

    if (themeToggle) {
        themeToggle.addEventListener('click', function() {
            const current = document.documentElement.getAttribute('data-bs-theme');
            setTheme(current === 'dark' ? 'light' : 'dark');
        });
    }

    // ==================== Sidebar Toggle ====================
    const toggle = document.getElementById('sidebarToggle');
    const sidebar = document.getElementById('sidebar');
    const mainContent = document.querySelector('.main-content');

    if (toggle && sidebar) {
        toggle.addEventListener('click', function() {
            sidebar.classList.toggle('collapsed');
            if (mainContent) mainContent.classList.toggle('expanded');
        });
    }

    // ==================== Auto-dismiss Alerts ====================
    document.querySelectorAll('.alert-dismissible').forEach(function(alert) {
        setTimeout(function() {
            const btn = alert.querySelector('.btn-close');
            if (btn) btn.click();
        }, 5000);
    });

    // ==================== Confirmation Modal ====================
    const confirmModal = document.getElementById('confirmModal');
    let pendingForm = null;

    if (confirmModal) {
        const modal = new bootstrap.Modal(confirmModal);
        const modalBody = document.getElementById('confirmModalBody');
        const modalOk = document.getElementById('confirmModalOk');

        // data-confirm-modal attributli form'lar uchun
        document.querySelectorAll('form[data-confirm-modal]').forEach(function(form) {
            form.addEventListener('submit', function(e) {
                if (form.dataset.confirmed === 'true') {
                    form.dataset.confirmed = '';
                    return;
                }
                e.preventDefault();
                pendingForm = form;
                modalBody.textContent = form.dataset.confirmModal;
                modal.show();
            });
        });

        // data-confirm attributli form'lar uchun (legacy)
        document.querySelectorAll('form[data-confirm]').forEach(function(form) {
            form.addEventListener('submit', function(e) {
                if (form.dataset.confirmed === 'true') {
                    form.dataset.confirmed = '';
                    return;
                }
                e.preventDefault();
                pendingForm = form;
                modalBody.textContent = form.dataset.confirm;
                modal.show();
            });
        });

        if (modalOk) {
            modalOk.addEventListener('click', function() {
                if (pendingForm) {
                    pendingForm.dataset.confirmed = 'true';
                    pendingForm.submit();
                    pendingForm = null;
                }
                modal.hide();
            });
        }
    }

    // ==================== Bulk Actions (Select All / Row Checkboxes) ====================
    const selectAll = document.getElementById('selectAll');
    const rowCheckboxes = document.querySelectorAll('.row-checkbox');
    const selectedCount = document.getElementById('selectedCount');

    function updateSelectedCount() {
        const checked = document.querySelectorAll('.row-checkbox:checked').length;
        if (selectedCount) {
            selectedCount.textContent = checked > 0 ? checked + ' ta tanlangan' : '';
        }
    }

    if (selectAll) {
        selectAll.addEventListener('change', function() {
            rowCheckboxes.forEach(function(cb) {
                cb.checked = selectAll.checked;
            });
            updateSelectedCount();
        });
    }

    rowCheckboxes.forEach(function(cb) {
        cb.addEventListener('change', function() {
            if (selectAll) {
                selectAll.checked = document.querySelectorAll('.row-checkbox:checked').length === rowCheckboxes.length;
            }
            updateSelectedCount();
        });
    });

    // ==================== Inline Editing ====================
    // O'chirish tugmasi
    document.addEventListener('click', function(e) {
        const btn = e.target.closest('.inline-delete-btn');
        if (btn) {
            const row = btn.closest('tr');
            const flag = row.querySelector('.delete-flag');
            if (flag) {
                flag.value = '1';
            }
            row.style.opacity = '0.3';
            row.style.textDecoration = 'line-through';
            btn.disabled = true;
        }
    });

    // ==================== Autocomplete Fields ====================
    document.querySelectorAll('.autocomplete-wrapper').forEach(function(wrapper) {
        const input = wrapper.querySelector('.autocomplete-input');
        const hiddenInput = wrapper.querySelector('.autocomplete-value');
        const resultsDiv = wrapper.querySelector('.autocomplete-results');
        const url = wrapper.dataset.url;
        let debounceTimer = null;

        if (!input || !hiddenInput || !resultsDiv || !url) return;

        input.addEventListener('input', function() {
            clearTimeout(debounceTimer);
            const term = input.value.trim();
            if (term.length < 2) {
                resultsDiv.classList.add('d-none');
                resultsDiv.innerHTML = '';
                return;
            }
            debounceTimer = setTimeout(function() {
                fetch(url + '&term=' + encodeURIComponent(term))
                    .then(function(r) { return r.json(); })
                    .then(function(data) {
                        resultsDiv.innerHTML = '';
                        if (data.results && data.results.length > 0) {
                            data.results.forEach(function(item) {
                                const div = document.createElement('div');
                                div.className = 'autocomplete-item';
                                div.textContent = item.label;
                                div.dataset.value = item.value;
                                div.addEventListener('click', function() {
                                    hiddenInput.value = item.value;
                                    input.value = item.label;
                                    resultsDiv.classList.add('d-none');
                                    resultsDiv.innerHTML = '';
                                });
                                resultsDiv.appendChild(div);
                            });
                            resultsDiv.classList.remove('d-none');
                        } else {
                            resultsDiv.classList.add('d-none');
                        }
                    });
            }, 300);
        });

        // Tashqariga bosganda yopish
        document.addEventListener('click', function(e) {
            if (!wrapper.contains(e.target)) {
                resultsDiv.classList.add('d-none');
            }
        });

        // Input tozalanganda hidden value ham tozalansin
        input.addEventListener('change', function() {
            if (input.value === '') {
                hiddenInput.value = '';
            }
        });
    });

    // ==================== M2M Filter Widget ====================
    document.querySelectorAll('.m2m-filter-widget').forEach(function(widget) {
        const available = widget.querySelector('.m2m-available');
        const chosen = widget.querySelector('.m2m-chosen');
        const addBtn = widget.querySelector('.m2m-add');
        const removeBtn = widget.querySelector('.m2m-remove');
        const searchAvailable = widget.querySelector('.m2m-search-available');
        const searchChosen = widget.querySelector('.m2m-search-chosen');

        if (!available || !chosen) return;

        // Qo'shish
        if (addBtn) {
            addBtn.addEventListener('click', function() {
                Array.from(available.selectedOptions).forEach(function(opt) {
                    const newOpt = opt.cloneNode(true);
                    newOpt.selected = true;
                    chosen.appendChild(newOpt);
                    opt.remove();
                });
            });
        }

        // Olib tashlash
        if (removeBtn) {
            removeBtn.addEventListener('click', function() {
                Array.from(chosen.selectedOptions).forEach(function(opt) {
                    const newOpt = opt.cloneNode(true);
                    newOpt.selected = false;
                    available.appendChild(newOpt);
                    opt.remove();
                });
            });
        }

        // Ikki marta bosish bilan qo'shish/olib tashlash
        available.addEventListener('dblclick', function() {
            if (addBtn) addBtn.click();
        });
        chosen.addEventListener('dblclick', function() {
            if (removeBtn) removeBtn.click();
        });

        // Qidiruv filtri
        function filterSelect(selectEl, query) {
            Array.from(selectEl.options).forEach(function(opt) {
                opt.style.display = opt.text.toLowerCase().includes(query.toLowerCase()) ? '' : 'none';
            });
        }

        if (searchAvailable) {
            searchAvailable.addEventListener('input', function() {
                filterSelect(available, this.value);
            });
        }
        if (searchChosen) {
            searchChosen.addEventListener('input', function() {
                filterSelect(chosen, this.value);
            });
        }

        // Form submit da barcha chosen optionlarni selected qilish
        const form = widget.closest('form');
        if (form) {
            form.addEventListener('submit', function() {
                Array.from(chosen.options).forEach(function(opt) {
                    opt.selected = true;
                });
            });
        }
    });

    // ==================== Popup Windows (FK add) ====================
    var _popupTargetField = null;

    window.handlePopupResponse = function(newId, newLabel) {
        if (_popupTargetField) {
            var selectEl = document.getElementById('fk_' + _popupTargetField);
            if (selectEl) {
                var option = document.createElement('option');
                option.value = newId;
                option.textContent = newLabel;
                option.selected = true;
                selectEl.appendChild(option);
            }
            _popupTargetField = null;
        }
    };

    document.querySelectorAll('.popup-add-btn').forEach(function(btn) {
        btn.addEventListener('click', function() {
            var url = btn.dataset.popupUrl;
            var field = btn.dataset.field;
            _popupTargetField = field;
            var w = 600, h = 500;
            var left = (screen.width - w) / 2;
            var top = (screen.height - h) / 2;
            window.open(url, 'popup_' + field, 'width=' + w + ',height=' + h + ',left=' + left + ',top=' + top + ',scrollbars=yes');
        });
    });

    // Qo'shish tugmasi
    document.querySelectorAll('.inline-add-btn').forEach(function(btn) {
        btn.addEventListener('click', function() {
            const modelName = btn.dataset.model;
            const fields = btn.dataset.fields.split(',');
            const tbody = document.getElementById('inline-body-' + modelName);
            if (!tbody) return;

            const idx = tbody.querySelectorAll('.inline-row').length;
            const tr = document.createElement('tr');
            tr.className = 'inline-row';

            let html = '';
            fields.forEach(function(f) {
                html += '<td><input type="text" name="' + modelName + '-' + idx + '-' + f + '" class="form-control form-control-sm" value=""></td>';
            });
            html += '<td class="text-center">';
            html += '<input type="hidden" name="' + modelName + '-' + idx + '-DELETE" value="0" class="delete-flag">';
            html += '<button type="button" class="btn btn-sm btn-outline-danger inline-delete-btn" title="O\'chirish"><i class="bi bi-trash"></i></button>';
            html += '</td>';

            tr.innerHTML = html;
            tbody.appendChild(tr);
        });
    });
});
