-- [gf-offline] Animated home backgrounds made from GIFs in Mod Studio. The mod build writes each one's frames to
-- gf_frames/<code>/000.png ... in the game folder, with frames.txt (one duration in ms a line); the background's still
-- picture is the first frame. After HomeController.ShowHomeBg shows a background that has frames, HomeController.Update
-- swaps the sprite of the still picture's Image (Background > prefab > picture) at those durations. A frame is read
-- the first time it is shown, so a long GIF doesn't stall the home screen; the textures are freed when the
-- background changes. Update is hooked only while a background plays, and unhooks itself when it stops.
-- With the game's Live2D background showing, nothing is changed.

do
	local ok, err = pcall(function()
		local util = require 'xlua.util'
		local File = CS.System.IO.File
		local root = CS.UnityEngine.Application.dataPath .. "/../gf_frames/"
		xlua.private_accessible(CS.HomeController)
		local anim = nil        -- {code, image, ms = {}, sprites = {}, textures = {}, i, next}
		local tick              -- the Update hook, set below

		local function free()
			if anim then
				for _, t in pairs(anim.textures) do
					pcall(CS.UnityEngine.Object.Destroy, t)
				end
			end
			anim = nil
			pcall(xlua.hotfix, CS.HomeController, "Update", nil)
		end

		local function durations(code)
			local path = root .. code .. "/frames.txt"
			if not File.Exists(path) then
				return nil
			end
			local ms = {}
			for v in string.gmatch(File.ReadAllText(path), "%d+") do
				ms[#ms + 1] = math.max(20, tonumber(v))
			end
			return #ms > 1 and ms or nil
		end

		local function sprite(i)
			if anim.sprites[i] then
				return anim.sprites[i]
			end
			local path = string.format("%s%s/%03d.png", root, anim.code, i - 1)
			if not File.Exists(path) then
				return nil
			end
			local tex = CS.UnityEngine.Texture2D(2, 2)
			CS.UnityEngine.ImageConversion.LoadImage(tex, File.ReadAllBytes(path))
			anim.textures[i] = tex
			anim.sprites[i] = CS.UnityEngine.Sprite.Create(tex, CS.UnityEngine.Rect(0, 0, tex.width, tex.height), CS.UnityEngine.Vector2(0.5, 0.5))
			return anim.sprites[i]
		end

		local function start(self, bgId)
			free()
			if self.currentLive2DBG ~= nil then
				return
			end
			local info = CS.GameData.listCosmeticMall:GetDataById(bgId)
			local code = info and info.itemInfo and info.itemInfo.code
			local ms = code and durations(code)
			if not ms then
				return
			end
			local bg = self.Background
			if bg == nil or bg.childCount == 0 or bg:GetChild(0).childCount == 0 then
				return
			end
			local image = bg:GetChild(0):GetChild(0):GetComponent(typeof(CS.UnityEngine.UI.Image))
			if image == nil then
				return
			end
			anim = {code = code, image = image, ms = ms, sprites = {}, textures = {}, i = 1,
			        next = CS.UnityEngine.Time.unscaledTime + ms[1] / 1000}
			tick()
		end

		local good, e = pcall(util.hotfix_ex, CS.HomeController, "ShowHomeBg", function(self, bgId)
			self:ShowHomeBg(bgId)
			local fine, why = pcall(start, self, bgId)
			if not fine then
				anim = nil
				GF_MOD_ERROR("home frames: start", why)
			end
		end)
		if not good then
			GF_MOD_ERROR("home frames: ShowHomeBg", e)
		end

		local step
		local function hook(on)
			pcall(xlua.hotfix, CS.HomeController, "Update", on and step or nil)
		end
		step = function(self)
			hook(false)
			self:Update()
			if not anim then
				return
			end
			hook(true)
			local now = CS.UnityEngine.Time.unscaledTime
			if now < anim.next then
				return
			end
			local fine, why = pcall(function()
				if anim.image == nil or anim.image:Equals(nil) then
					free()
					return
				end
				local i = anim.i % #anim.ms + 1
				local s = sprite(i)
				if s then
					anim.image.sprite = s
				end
				anim.i = i
				-- behind by more than a frame (the game was busy): carry on from now rather than catching up
				anim.next = anim.next + anim.ms[i] / 1000
				if anim.next < now then
					anim.next = now + anim.ms[i] / 1000
				end
			end)
			if not fine then
				free()
				GF_MOD_ERROR("home frames", why)
			end
		end

		tick = function()
			local hooked, why = pcall(xlua.hotfix, CS.HomeController, "Update", step)
			if not hooked then
				anim = nil
				GF_MOD_ERROR("home frames: Update", why)
			end
		end
	end)
	if not ok then
		GF_MOD_ERROR("home_frames", err)
	end
end
