import re
import time
from helium import *
import expander


class Executor():
	@classmethod
	def exec_operation(cls, operation_dict, variables=None):
		if variables:
			resolved = dict(operation_dict)
			for k in ("objects", "values", "assert_spec"):
				if k in resolved:
					resolved[k] = expander.resolve_variables(resolved[k], variables)
			operation_dict = resolved

		action = operation_dict["action"]
		if action in {"click","dblclick"}:
			cls.exec_click(operation_dict)
		elif action in {"select"}:
			cls.exec_select(operation_dict)
		elif action in {"input"}:
			cls.exec_input(operation_dict)
		elif action in {"wait"}:
			cls.exec_wait(operation_dict)
		elif action in {"assert"}:
			cls.exec_assert(operation_dict)
		elif action in {"save"}:
			cls.exec_save(operation_dict, variables)

		return True

	@classmethod
	def update_status_badge(cls, status_text):
		try:
			get_driver().execute_script(
				"""
				var id = 'browser-operation-status-badge';
				var el = document.getElementById(id);
				if (!el) {
					el = document.createElement('div');
					el.id = id;
					el.style.cssText = 'position:fixed;bottom:16px;left:16px;z-index:999999;pointer-events:none;background:rgba(15,23,42,0.88);color:#F8FAFC;padding:10px 14px;border-radius:8px;font-family:sans-serif;font-size:13px;font-weight:600;box-shadow:0 4px 12px rgba(0,0,0,0.25);border:1px solid rgba(148,163,184,0.35);';
					if (document.body) { document.body.appendChild(el); }
				}
				if (el) { el.textContent = arguments[0]; }
				""",
				status_text
			)
		except Exception:
			pass

	@classmethod
	def _unwrap(cls, value):
		if isinstance(value, list):
			return value[0] if len(value) > 0 else ""
		return value

	@classmethod
	def _find_object(cls,operation_dict):
		return Text(cls._unwrap(operation_dict["objects"]))

	@classmethod
	def _click_by_css_if_visible(cls, css_selector):
		for el in get_driver().find_elements("css selector", css_selector):
			get_driver().execute_script("arguments[0].scrollIntoView({inline: 'center', block: 'center'});", el)
			if el.is_displayed():
				el.click()
				return True
		return False

	@classmethod
	def exec_click(cls,operation_dict):
		target = cls._unwrap(operation_dict["objects"])
		if cls._click_by_css_if_visible(f"input[type='submit'][value='{target}']"):
			return True
		if cls._click_by_css_if_visible(f"[title='{target}']"):
			return True
		try:
			click(target)
		except Exception:
			if cls._click_by_css_if_visible(f"[title='{target}']"):
				return True
			wait_until(
				lambda: Text(target).exists() or Button(target).exists() or Link(target).exists(),
				timeout_secs=20
			)
			try:
				click(target)
			except Exception:
				obj = cls._find_object(operation_dict)
				click(obj)
		return True

	@classmethod
	def exec_input(cls,operation_dict):
		val = cls._unwrap(operation_dict["values"])
		target = cls._unwrap(operation_dict["objects"])
		write(val, into=target)
		return True

	@classmethod
	def exec_select(cls,operation_dict):
		target = cls._unwrap(operation_dict["objects"])
		val = cls._unwrap(operation_dict["values"])
		select(target, val)
		return True

	@classmethod
	def exec_wait(cls,operation_dict):
		target = cls._unwrap(operation_dict["objects"])
		if operation_dict["second"] > 0:
			time.sleep(operation_dict["second"])
		elif target != "":
			wait_until(Text(target).exists,timeout_secs=30)
		else:
			raise ValueError(f"Wait for nothing.")
		return True

	@classmethod
	def _as_list(cls, value):
		if value is None:
			return []
		return value if isinstance(value, list) else [value]

	@classmethod
	def _get_field_actual_value(cls, driver, label_name):
		return driver.execute_script(
			"""
			var target = arguments[0].trim();
			function norm(s) { return (s || '').replace(/\\*/g, '').replace(/\\s+/g, ' ').trim(); }

			// 1. <label for="..."> に対応する input / textarea / select を探す
			var labels = document.querySelectorAll('label');
			for (var i = 0; i < labels.length; i++) {
				var lbl = labels[i];
				var lblText = norm(lbl.textContent);
				if (lblText === target || lblText.indexOf(target) === 0) {
					var forId = lbl.getAttribute('for');
					var ctrl = forId ? document.getElementById(forId) : lbl.querySelector('input,select,textarea');
					if (ctrl) {
						if (ctrl.tagName === 'SELECT') {
							return ctrl.selectedIndex >= 0 ? ctrl.options[ctrl.selectedIndex].text.trim() : '';
						}
						return (ctrl.value || '').trim();
					}
				}
			}

			// 2. 詳細画面の .attribute (.label + .value) を探す (Redmine形式)
			var attrs = document.querySelectorAll('.attribute');
			for (var j = 0; j < attrs.length; j++) {
				var attrLbl = attrs[j].querySelector('.label');
				var attrVal = attrs[j].querySelector('.value');
				if (attrLbl && attrVal && norm(attrLbl.textContent).replace(/:$/, '') === target) {
					return attrVal.textContent.trim();
				}
			}

			// 3. テーブルの th + td を探す
			var ths = document.querySelectorAll('th');
			for (var k = 0; k < ths.length; k++) {
				if (norm(ths[k].textContent).replace(/:$/, '') === target && ths[k].nextElementSibling) {
					return ths[k].nextElementSibling.textContent.trim();
				}
			}
			return null;
			""",
			label_name
		)

	@classmethod
	def exec_assert(cls, operation_dict):
		spec = operation_dict.get("assert_spec", {})
		driver = get_driver()
		body_text = driver.find_element("tag name", "body").text

		for expected_url in cls._as_list(spec.get("url")):
			if expected_url not in driver.current_url:
				raise AssertionError(f"Assert url failed: expected '{expected_url}' in '{driver.current_url}'")

		for expected_text in cls._as_list(spec.get("text")):
			if expected_text not in body_text:
				raise AssertionError(f"Assert text failed: '{expected_text}' not found on page")

		for forbidden_text in cls._as_list(spec.get("not_text")):
			if forbidden_text in body_text:
				raise AssertionError(f"Assert not_text failed: '{forbidden_text}' was found on page")

		fields = spec.get("fields", {})
		if isinstance(fields, dict):
			for label_name, expected_val in fields.items():
				actual_val = cls._get_field_actual_value(driver, str(label_name))
				if actual_val is None:
					raise AssertionError(f"Assert fields failed: field '{label_name}' not found")
				expected_choices = [str(v) for v in cls._as_list(expected_val)]
				if actual_val not in expected_choices and not any(exp in actual_val for exp in expected_choices):
					raise AssertionError(f"Assert fields failed for '{label_name}': expected {expected_choices}, got '{actual_val}'")

		return True

	@classmethod
	def exec_save(cls, operation_dict, variables=None):
		spec = operation_dict.get("save_spec", {})
		var_name = spec.get("var", "")
		driver = get_driver()

		if spec.get("from") == "url":
			raw = driver.current_url
		elif "field" in spec:
			raw = cls._get_field_actual_value(driver, str(spec["field"]))
		elif "css" in spec:
			raw = driver.find_element("css selector", str(spec["css"])).text.strip()
		else:
			raise ValueError(f"Invalid save_spec: {spec}")

		if raw is None:
			raise ValueError(f"Save target not found: {spec}")

		val = str(raw)
		if spec.get("regex"):
			m = re.search(str(spec["regex"]), val)
			if not m:
				raise ValueError(f"Save regex '{spec['regex']}' did not match '{val}'")
			val = m.group(1) if m.groups() else m.group(0)

		if variables is not None and var_name:
			variables[var_name] = val
		return True