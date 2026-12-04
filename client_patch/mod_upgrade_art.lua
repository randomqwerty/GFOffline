-- [gf-offline] Neural Upgrades added by mods (server option plain_upgrades: upgrade row ids) use the base doll's pictures.
-- Between steps 1 and 2 the client shows a doll's "<code>_mod" small picture and card (GunInfo.GetSmallPicCode,
-- CommonPicLoader.Builder.Build/CheckSmallImage through Gun.isPicMindupdated). Only dolls with an upgrade of the game's own
-- have those pictures in their bundles, so a mod-made upgrade showed a blank picture until step 3. From step 3 the
-- upgrade row's own code is used, as before.
-- Other screens (the Neural Upgrade screen, battle) ask ResManager for "<code>_mod..." paths directly; for the codes in
-- plain_codes those paths are loaded without "_mod", which is the base doll's picture.

do
	local ok, err = pcall(function()
		local list = GF_OPTIONS.plain_upgrades
		if list == nil or list == "" then
			return
		end
		local util = require 'xlua.util'
		local plain = {}
		for id in string.gmatch(list, "%d+") do
			plain[tonumber(id)] = true
			plain[tonumber(id) - 20000] = true
		end
		local function is_plain(info)
			return info ~= nil and plain[info.id] == true
		end

		util.hotfix_ex(CS.GunInfo, 'GetSmallPicCode', function(self, skinId, mod)
			if is_plain(self) and mod < 3 then
				return self:GetSmallPicCode(skinId, 0)
			end
			return self:GetSmallPicCode(skinId, mod)
		end)
		util.hotfix_ex(CS.GF.Battle.Gun, 'isPicMindupdated', function(self)
			local good, info = pcall(function() return self.info end)
			if good and is_plain(info) and self.mod < 3 then
				return false
			end
			return self:isPicMindupdated()
		end)
		local codes = {}
		for code in string.gmatch(GF_OPTIONS.plain_codes or "", "[^,]+") do
			codes[code] = true
		end
		local function plain_path(path)
			if type(path) ~= "string" or not path:find("_mod", 1, true) then
				return path
			end
			return (path:gsub("([^/]+)_mod", function(code)
				if codes[code] then
					return code
				end
			end))
		end
		if next(codes) ~= nil then
			local Res = CS.ResManager
			util.hotfix_ex(Res, 'GetObjectByPathAsync', function(finish, path, ...)
				return Res.GetObjectByPathAsync(finish, plain_path(path), ...)
			end)
			util.hotfix_ex(Res, 'GetObjectByPath', function(path, ...)
				return Res.GetObjectByPath(plain_path(path), ...)
			end)
		end
		print("[gf-offline] mod-made Neural Upgrades use the base doll's pictures")
	end)
	if not ok then
		GF_MOD_ERROR("mod_upgrade_art", err)
	end
end
