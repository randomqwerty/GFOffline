-- [gf-offline] Dolls added by mods (ids 8001-8199) are numbered 801-999 in the index and on their cards.
-- The client shows GunInfo.uiId (the id; id - 20000 for Neural Upgrade rows), and its number labels hold three digits,
-- so every 80xx doll read "800". The game's own dolls end at 425.

do
	local ok, err = pcall(function()
		local util = require 'xlua.util'
		util.hotfix_ex(CS.GunInfo, 'get_uiId', function(self)
			local shown = self.uiId
			local n = tonumber(shown)
			if n ~= nil and n >= 8001 and n <= 8199 then
				return tostring(n - 7200)
			end
			return shown
		end)
	end)
	if not ok then
		GF_MOD_ERROR("doll_numbers", err)
	end
end
