-- [gf-offline] Menu keys: keyboard keys that click a spot on the screen, on any screen outside fights.
-- F8 (the launcher's Keys tab can change it) opens setup over the screen: click a spot, then press its key. Click a
-- marker to give it another key, Delete to remove it (or right-click it); right-click elsewhere cancels. Keys belong
-- to the screen they were set on. F8 again closes setup. Esc is left alone: some screens read it straight from Input
-- to go back.
-- Outside setup each key of the screen shows as a small circle with its key at its spot, on a canvas of its own with no
-- raycaster, so it takes no clicks; not in fights. The setup bar's Labels button shows or hides them, and its Clear
-- this screen button (clicked twice) removes every key of the screen.
-- A screen is CommonSceneManagerController.currentSceneName, the game's own: most menus (Formation, the shop, the dorm,
-- mission selection) are prefabs pushed on its sceneStack over the Home scene, and it names the top one (or its
-- restLastSceneName, or the active Unity scene when the stack is empty). Popups within a screen share its keys.
-- Saved in gf_menu_keys.txt next to the game data, screen,key,x,y a line: x and y from 0 to 1 across the window from
-- its bottom left; a line labels=off when the circles are hidden. Read at start and each
-- time setup opens (the launcher can edit it).
--
-- A key press clicks the spot as the mouse would: EventSystem.RaycastAll there, then pointer down to the first handler
-- up from the top hit, and up and click to the pressed object, as StandaloneInputModule does (ExecuteEvents' generic
-- methods can't be called from xLua). Only the game's UI is clicked this way; what the game picks with its own
-- raycasts (map nodes, the dorm) is not.
-- Nothing fires in a fight (a Battle scene loaded, or BattleUIController showing), while a text box has the keyboard,
-- or in setup. Run from CommonInputManager.Update, the game's own key handler, which is on every screen; in setup the
-- game's key listeners are skipped, so the key being set doesn't also act.

do
	local ok, err = pcall(function()
		local U = CS.UnityEngine
		local ES = U.EventSystems
		local SM = U.SceneManagement.SceneManager
		local I = U.Input
		local File = CS.System.IO.File
		local Manager = CS.CommonInputManager
		xlua.private_accessible(Manager)

		local FILE = U.Application.dataPath .. "/../gf_menu_keys.txt"
		local NEAR = 28          -- pixels from a marker that pick it

		-- Unity KeyCode name -> what a marker shows (client_settings.KEY_LABELS)
		local LABELS = {
			Space = "SPACE", Escape = "ESC", Return = "ENTER", KeypadEnter = "Num Enter", Tab = "TAB", Backspace = "BKSP",
			BackQuote = "`", Minus = "-", Equals = "=", LeftBracket = "[", RightBracket = "]", Backslash = "\\",
			Semicolon = ";", Quote = "'", Comma = ",", Period = ".", Slash = "/",
			UpArrow = "Up", DownArrow = "Down", LeftArrow = "Left", RightArrow = "Right",
			LeftShift = "L Shift", RightShift = "R Shift", LeftControl = "L Ctrl", RightControl = "R Ctrl",
			LeftAlt = "L Alt", RightAlt = "R Alt", Insert = "INS", Delete = "DEL", Home = "HOME", End = "END",
			PageUp = "PgUp", PageDown = "PgDn",
		}
		for c = string.byte("A"), string.byte("Z") do
			LABELS[string.char(c)] = string.char(c)
		end
		for n = 0, 9 do
			LABELS["Alpha" .. n] = tostring(n)
			LABELS["Keypad" .. n] = "Num " .. n
		end
		for n = 1, 12 do
			LABELS["F" .. n] = "F" .. n
		end

		local SETUP_KEY = GF_OPTIONS["key.menu_setup"] or "F8"
		if LABELS[SETUP_KEY] == nil then
			SETUP_KEY = "F8"
		end
		-- keys setup uses for itself
		local RESERVED = {Escape = true, [SETUP_KEY] = true}
		local BINDABLE = {}
		for name in pairs(LABELS) do
			if not RESERVED[name] then
				BINDABLE[#BINDABLE + 1] = name
			end
		end
		table.sort(BINDABLE)

		local codes = {}
		local function code(name)
			local c = codes[name]
			if c == nil then
				c = U.KeyCode[name]
				codes[name] = c
			end
			return c
		end

		local function alive(o)
			return o ~= nil and not o:Equals(nil)
		end

		local reported = 0
		local function report(where, e)
			if reported < 5 then
				reported = reported + 1
				GF_MOD_ERROR(where, e)
			end
		end

		-- ------------------------------------------------------------ the saved keys

		local binds = {}         -- {screen, key, x, y}
		local show_labels = true
		local changes = 0        -- counts loads and saves, so the labels are drawn again after one

		local function load()
			binds, show_labels = {}, true
			changes = changes + 1
			if not File.Exists(FILE) then
				return
			end
			for line in string.gmatch(File.ReadAllText(FILE), "[^\r\n]+") do
				if string.match(line, "^%s*labels=off%s*$") then
					show_labels = false
				end
				local screen, key, x, y = string.match(line, "^%s*([^,]+),(%w+),([%d%.]+),([%d%.]+)%s*$")
				x, y = tonumber(x), tonumber(y)
				if screen ~= nil and screen ~= "*" and LABELS[key] ~= nil and not RESERVED[key] and x ~= nil and y ~= nil and x <= 1 and y <= 1 then
					binds[#binds + 1] = {screen = screen, key = key, x = x, y = y}
				end
			end
		end

		local function save()
			local out = {}
			for _, b in ipairs(binds) do
				out[#out + 1] = string.format("%s,%s,%.4f,%.4f\n", b.screen, b.key, b.x, b.y)
			end
			if not show_labels then
				out[#out + 1] = "labels=off\n"
			end
			File.WriteAllText(FILE, table.concat(out))
			changes = changes + 1
		end

		-- takes out other keys of b's screen on b's key
		local function only(b)
			for i = #binds, 1, -1 do
				local o = binds[i]
				if o ~= b and o.screen == b.screen and o.key == b.key then
					table.remove(binds, i)
				end
			end
		end

		local function remove(b)
			for i = #binds, 1, -1 do
				if binds[i] == b then
					table.remove(binds, i)
				end
			end
		end

		local function screen_name()
			local good, name = pcall(function() return CS.CommonSceneManagerController.instance.currentSceneName end)
			if good and name ~= nil and name ~= "" then
				return name
			end
			return SM.GetActiveScene().name
		end

		local function in_fight()
			for i = 0, SM.sceneCount - 1 do
				local name = SM.GetSceneAt(i).name
				if name ~= nil and string.find(name, "Battle", 1, true) then
					return true
				end
			end
			local screen = screen_name()
			if screen ~= nil and string.find(screen, "Battle", 1, true) then
				return true
			end
			local good, ui = pcall(function() return CS.BattleUIController.Instance end)
			return good and alive(ui) and ui.gameObject.activeInHierarchy
		end

		local function typing()
			local es = ES.EventSystem.current
			if not alive(es) then
				return false
			end
			local go = es.currentSelectedGameObject
			if not alive(go) then
				return false
			end
			local field = go:GetComponent(typeof(U.UI.InputField))
			return alive(field) and field.isFocused
		end

		-- the keys on this screen: key -> bind
		local function keys_for(screen)
			local out = {}
			for _, b in ipairs(binds) do
				if b.screen == screen then
					out[b.key] = b
				end
			end
			return out
		end

		-- ------------------------------------------------------------ clicking

		local DOWN = typeof(ES.IPointerDownHandler)
		local UP = typeof(ES.IPointerUpHandler)
		local CLICK = typeof(ES.IPointerClickHandler)

		local function handlers(go, kind)
			local out = {}
			local list = go:GetComponents(kind)
			for i = 0, list.Length - 1 do
				local c = list[i]
				local good, on = pcall(function() return c.isActiveAndEnabled end)
				if not good or on then
					out[#out + 1] = c
				end
			end
			return out
		end

		-- the first object up from go with a handler of kind, and its handlers
		local function up_from(go, kind)
			local t = go.transform
			while t ~= nil do
				local found = handlers(t.gameObject, kind)
				if #found > 0 then
					return t.gameObject, found
				end
				t = t.parent
			end
			return nil, {}
		end

		local function click_at(px, py)
			local es = ES.EventSystem.current
			if not alive(es) then
				return false
			end
			local data = ES.PointerEventData(es)
			data.position = U.Vector2(px, py)
			local hits = CS.System.Collections.Generic.List(ES.RaycastResult)()
			es:RaycastAll(data, hits)
			if hits.Count == 0 then
				return false
			end
			local hit = hits[0]
			local over = hit.gameObject
			data.pointerCurrentRaycast = hit
			data.pointerPressRaycast = hit
			data.pressPosition = data.position
			data.button = ES.PointerEventData.InputButton.Left
			data.eligibleForClick = true
			data.clickCount = 1
			data.clickTime = U.Time.unscaledTime
			local pressed, downs = up_from(over, DOWN)
			for _, c in ipairs(downs) do
				c:OnPointerDown(data)
			end
			local clicked = up_from(over, CLICK)
			pressed = pressed or clicked
			if pressed == nil then
				return false
			end
			data.pointerPress = pressed
			data.rawPointerPress = over
			for _, c in ipairs(handlers(pressed, UP)) do
				c:OnPointerUp(data)
			end
			if clicked ~= nil and clicked == pressed then
				for _, c in ipairs(handlers(pressed, CLICK)) do
					c:OnPointerClick(data)
				end
			end
			return true
		end

		-- ------------------------------------------------------------ setup overlay

		local setup = nil        -- {screen, placing = {x, y}, selected = bind}
		local ui = nil           -- {root, banner, toggle, clear, clear_face, markers = {}}
		local the_font = nil

		local function font()
			if not alive(the_font) then
				local existing = U.Object.FindObjectOfType(typeof(U.UI.Text))
				the_font = alive(existing) and existing.font or U.Resources.GetBuiltinResource(typeof(U.Font), "Arial.ttf")
			end
			return the_font
		end

		local function child(parent, name)
			local go = U.GameObject(name)
			go.transform:SetParent(parent.transform, false)
			return go, go:AddComponent(typeof(U.RectTransform))
		end

		local function label(parent, size, color)
			local go, rect = child(parent, "Text")
			rect.anchorMin = U.Vector2(0, 0)
			rect.anchorMax = U.Vector2(1, 1)
			rect.sizeDelta = U.Vector2(0, 0)
			local text = go:AddComponent(typeof(U.UI.Text))
			text.font = font()
			text.fontSize = size
			text.color = color
			text.alignment = U.TextAnchor.MiddleCenter
			text.raycastTarget = false
			text.horizontalOverflow = U.HorizontalWrapMode.Wrap
			return text, rect
		end

		local TOGGLE_W, TOGGLE_H, TOGGLE_GAP, BAR_H, BUTTONS = 200, 48, 12, 76, 2

		-- a white circle with a dark rim, tinted by its Image's colour
		local circle_sprite = nil
		local function circle()
			if alive(circle_sprite) then
				return circle_sprite
			end
			local n = 64
			local tex = U.Texture2D(n, n)
			for y = 0, n - 1 do
				for x = 0, n - 1 do
					local d = math.sqrt((x + 0.5 - n / 2) ^ 2 + (y + 0.5 - n / 2) ^ 2)
					local a = math.max(0, math.min(1, n / 2 - d))
					local v = d > n / 2 - 5 and 0.15 or 1
					tex:SetPixel(x, y, U.Color(v, v, v, a))
				end
			end
			tex:Apply()
			circle_sprite = U.Sprite.Create(tex, U.Rect(0, 0, n, n), U.Vector2(0.5, 0.5))
			return circle_sprite
		end

		local function make_ui()
			local root = U.GameObject("GFMenuKeys")
			U.Object.DontDestroyOnLoad(root)
			local canvas = root:AddComponent(typeof(U.Canvas))
			canvas.renderMode = U.RenderMode.ScreenSpaceOverlay
			canvas.sortingOrder = 32000
			root:AddComponent(typeof(U.UI.GraphicRaycaster))
			ui = {root = root, markers = {}}
			-- the shade takes the clicks, so setup clicks don't reach the game
			local shade, rect = child(root, "Shade")
			rect.anchorMin = U.Vector2(0, 0)
			rect.anchorMax = U.Vector2(1, 1)
			rect.sizeDelta = U.Vector2(0, 0)
			shade:AddComponent(typeof(U.UI.Image)).color = U.Color(0, 0, 0, 0.3)
			local bar, bar_rect = child(root, "Banner")
			bar_rect.anchorMin = U.Vector2(0, 1)
			bar_rect.anchorMax = U.Vector2(1, 1)
			bar_rect.pivot = U.Vector2(0.5, 1)
			bar_rect.sizeDelta = U.Vector2(0, BAR_H)
			local back = bar:AddComponent(typeof(U.UI.Image))
			back.color = U.Color(0, 0, 0, 0.8)
			back.raycastTarget = false
			local banner, banner_rect = label(bar, 22, U.Color(1, 1, 1, 1))
			banner_rect.offsetMax = U.Vector2(-(BUTTONS * (TOGGLE_W + TOGGLE_GAP) + TOGGLE_GAP), 0)
			ui.banner = banner
			-- the bar's buttons: setup reads clicks itself, so these only show where to click (button_hit)
			local function button(name, slot)
				local go, rect = child(bar, name)
				rect.anchorMin = U.Vector2(1, 0.5)
				rect.anchorMax = U.Vector2(1, 0.5)
				rect.pivot = U.Vector2(1, 0.5)
				rect.anchoredPosition = U.Vector2(-TOGGLE_GAP - (slot - 1) * (TOGGLE_W + TOGGLE_GAP), 0)
				rect.sizeDelta = U.Vector2(TOGGLE_W, TOGGLE_H)
				local face = go:AddComponent(typeof(U.UI.Image))
				face.color = U.Color(0.3, 0.3, 0.3, 1)
				face.raycastTarget = false
				return label(go, 20, U.Color(1, 1, 1, 1)), face
			end
			ui.toggle = button("Labels", 1)
			ui.clear, ui.clear_face = button("Clear", 2)
		end

		-- slot 1 is the rightmost button
		local function button_hit(slot, px, py)
			local w, h = U.Screen.width, U.Screen.height
			local right = w - TOGGLE_GAP - (slot - 1) * (TOGGLE_W + TOGGLE_GAP)
			return px >= right - TOGGLE_W and px <= right
				and py >= h - BAR_H / 2 - TOGGLE_H / 2 and py <= h - BAR_H / 2 + TOGGLE_H / 2
		end

		local COLORS = {
			here = {1, 0.85, 0.2}, selected = {1, 0.45, 0.2}, placing = {1, 1, 1},
		}

		local function marker(x, y, text, kind)
			local go, rect = child(ui.root, "Marker")
			rect.anchorMin = U.Vector2(x, y)
			rect.anchorMax = U.Vector2(x, y)
			rect.pivot = U.Vector2(0.5, 0.5)
			rect.sizeDelta = U.Vector2(math.max(44, 14 * #text + 16), 32)
			local c = COLORS[kind]
			local image = go:AddComponent(typeof(U.UI.Image))
			image.color = U.Color(c[1], c[2], c[3], 0.9)
			image.raycastTarget = false
			label(go, 18, U.Color(0, 0, 0, 1)).text = text
			ui.markers[#ui.markers + 1] = go
		end

		local function shown()
			local out = {}
			for _, b in ipairs(binds) do
				if b.screen == setup.screen then
					out[#out + 1] = b
				end
			end
			return out
		end

		local function redraw()
			for _, go in ipairs(ui.markers) do
				U.Object.Destroy(go)
			end
			ui.markers = {}
			for _, b in ipairs(shown()) do
				local kind = b == setup.selected and "selected" or "here"
				marker(b.x, b.y, LABELS[b.key], kind)
			end
			if setup.placing ~= nil then
				marker(setup.placing.x, setup.placing.y, "?", "placing")
			end
			local text
			if setup.placing ~= nil then
				text = "Press the key for this spot. Right-click: cancel."
			elseif setup.selected ~= nil then
				text = "Press a new key for this spot. Delete: remove it. Right-click: back."
			else
				text = "Menu keys on " .. setup.screen .. ". Click a spot to give it a key; click a marker to change it, right-click to remove it. "
					.. LABELS[SETUP_KEY] .. ": done."
			end
			ui.banner.text = text
			ui.toggle.text = show_labels and "Labels: shown" or "Labels: hidden"
			ui.clear.text = setup.clearing and "Click again to clear" or "Clear this screen"
			ui.clear_face.color = setup.clearing and U.Color(0.7, 0.15, 0.1, 1) or U.Color(0.3, 0.3, 0.3, 1)
		end

		local function open_setup()
			load()
			if ui == nil or not alive(ui.root) then
				make_ui()
			end
			ui.root:SetActive(true)
			setup = {screen = screen_name()}
			redraw()
		end

		local function close_setup()
			setup = nil
			if ui ~= nil and alive(ui.root) then
				for _, go in ipairs(ui.markers) do
					U.Object.Destroy(go)
				end
				ui.markers = {}
				ui.root:SetActive(false)
			end
		end

		local function tip(text)
			pcall(function() CS.CommonController.LightMessageTips(text) end)
		end

		local function nearest(px, py)
			local w, h = U.Screen.width, U.Screen.height
			local best, best_d = nil, NEAR
			for _, b in ipairs(shown()) do
				local d = math.sqrt((b.x * w - px) ^ 2 + (b.y * h - py) ^ 2)
				if d <= best_d then
					best, best_d = b, d
				end
			end
			return best
		end

		local function setup_tick()
			if screen_name() ~= setup.screen or in_fight() then
				close_setup()
				return
			end
			if I.GetKeyDown(code(SETUP_KEY)) then
				close_setup()
				return
			end
			local left, right = I.GetMouseButtonDown(0), I.GetMouseButtonDown(1)
			-- Clear this screen asks for a second click; anything else in between calls it off
			local clearing = setup.clearing
			setup.clearing = nil
			if left and button_hit(2, I.mousePosition.x, I.mousePosition.y) then
				if clearing then
					for i = #binds, 1, -1 do
						if binds[i].screen == setup.screen then
							table.remove(binds, i)
						end
					end
					save()
					setup.placing, setup.selected = nil, nil
				elseif #shown() > 0 then
					setup.clearing = true
				end
				redraw()
				return
			end
			if clearing and not (left or right or I.anyKeyDown) then
				setup.clearing = true
			elseif clearing then
				redraw()
			end
			if left and button_hit(1, I.mousePosition.x, I.mousePosition.y) then
				show_labels = not show_labels
				save()
				redraw()
				return
			end
			if left or right then
				local m = I.mousePosition
				local near = nearest(m.x, m.y)
				setup.placing, setup.selected = nil, nil
				if right then
					if near ~= nil then
						remove(near)
						save()
					end
				elseif near ~= nil then
					setup.selected = near
				else
					setup.placing = {x = math.max(0, math.min(1, m.x / U.Screen.width)), y = math.max(0, math.min(1, m.y / U.Screen.height))}
				end
				redraw()
				return
			end
			if setup.selected ~= nil and (I.GetKeyDown(code("Delete")) or I.GetKeyDown(code("Backspace"))) then
				remove(setup.selected)
				setup.selected = nil
				save()
				redraw()
				return
			end
			if setup.placing == nil and setup.selected == nil then
				return
			end
			for _, name in ipairs(BINDABLE) do
				if I.GetKeyDown(code(name)) then
					local b = setup.selected
					if b ~= nil then
						b.key = name
					else
						b = {screen = setup.screen, key = name, x = setup.placing.x, y = setup.placing.y}
						binds[#binds + 1] = b
					end
					only(b)
					save()
					setup.placing, setup.selected = nil, nil
					redraw()
					return
				end
			end
		end

		-- ------------------------------------------------------------ the labels outside setup

		local tags = nil         -- {root, circles = {}, drawn}


		local function draw_tags(want, screen)
			if tags == nil or not alive(tags.root) then
				local root = U.GameObject("GFMenuKeyLabels")
				U.Object.DontDestroyOnLoad(root)
				local canvas = root:AddComponent(typeof(U.Canvas))
				canvas.renderMode = U.RenderMode.ScreenSpaceOverlay
				canvas.sortingOrder = 31999
				tags = {root = root, circles = {}}      -- no GraphicRaycaster: clicks go through
			end
			for _, go in ipairs(tags.circles) do
				U.Object.Destroy(go)
			end
			tags.circles = {}
			tags.drawn = want
			tags.root:SetActive(want ~= "")
			if want == "" then
				return
			end
			for _, b in pairs(keys_for(screen)) do
				local text = LABELS[b.key]
				local go, rect = child(tags.root, "Label")
				rect.anchorMin = U.Vector2(b.x, b.y)
				rect.anchorMax = U.Vector2(b.x, b.y)
				rect.pivot = U.Vector2(0.5, 0.5)
				rect.sizeDelta = U.Vector2(math.max(30, 10 * #text + 14), 30)
				local c = COLORS.here
				local image = go:AddComponent(typeof(U.UI.Image))
				image.sprite = circle()
				image.color = U.Color(c[1], c[2], c[3], 0.85)
				image.raycastTarget = false
				label(go, 16, U.Color(0, 0, 0, 1)).text = text
				tags.circles[#tags.circles + 1] = go
			end
		end

		-- the labels for this screen, drawn again only when the screen or the keys change
		local function sync_tags()
			local want, screen = "", nil
			if show_labels and setup == nil and #binds > 0 then
				screen = screen_name()
				if not in_fight() then
					want = screen .. "#" .. changes
				end
			end
			if (tags == nil or not alive(tags.root)) and want == "" then
				return
			end
			if tags ~= nil and tags.drawn == want and alive(tags.root) then
				return
			end
			draw_tags(want, screen)
		end

		-- ------------------------------------------------------------ every frame

		local function keys_tick()
			if setup ~= nil then
				setup_tick()
				return
			end
			if I.GetKeyDown(code(SETUP_KEY)) then
				if in_fight() then
					return
				end
				if typing() then
					return
				end
				open_setup()
				return
			end
			if #binds == 0 then
				return
			end
			local pressed = nil
			for key, b in pairs(keys_for(screen_name())) do
				if I.GetKeyDown(code(key)) then
					pressed = pressed or {}
					pressed[#pressed + 1] = b
				end
			end
			if pressed == nil or in_fight() or typing() then
				return
			end
			for _, b in ipairs(pressed) do
				if not click_at(b.x * U.Screen.width, b.y * U.Screen.height) then
					tip("Nothing to click there (" .. LABELS[b.key] .. ")")
				end
			end
		end

		local function tick()
			local good, e = pcall(keys_tick)
			-- after the keys, so the labels go as setup opens and come back as it closes
			local fine, why = pcall(sync_tags)
			if not fine then
				report("menu key labels", why)
				show_labels = false
			end
			if not good then
				error(e, 0)
			end
		end

		local step
		local function hook(on)
			xlua.hotfix(Manager, "Update", on and step or nil)
		end
		step = function(self)
			hook(false)
			if setup == nil then
				local good, e = pcall(self.Update, self)
				if not good then
					report("menu keys: the game's key handler", e)
				end
			end
			hook(true)
			local good, e = pcall(tick)
			if not good then
				report("menu keys", e)
				pcall(close_setup)
			end
		end

		load()
		hook(true)
		print("[gf-offline] menu keys on (" .. #binds .. ")")
	end)
	if not ok then
		GF_MOD_ERROR("menu_keys", err)
	end
end
