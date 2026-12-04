-- [gf-offline] Theater boss score: the client works it out itself from the echelons against the boss's coefficients
-- (TheaterTeamData.GetScoreAgainstBoss, the "total score" on the echelon screen), and the server only scores the
-- boss when asked (Theater/bossBattle, no body). Before that call the client's score goes to Theater/bossScoreOffline
-- (gfserver/theater.py); the boss call follows in its reply, or after it fails.
do
	local ok, err = pcall(function()
		local util = require 'xlua.util'
		local Conn = CS.ConnectionController
		util.hotfix_ex(CS.RequestTheaterBossBattleFinish, 'Request', function(self)
			local score = nil
			pcall(function()
				local area = CS.GameData.mTheaterExerciseAction.mAreaInfo
				score = CS.TheaterTeamData.instance:GetScoreAgainstBoss(area)
			end)
			if type(score) ~= "number" then
				return self:Request()
			end
			local sent = false
			local function go()
				if not sent then
					sent = true
					self:Request()
				end
			end
			local good = pcall(Conn.CreateConnection, "Theater/bossScoreOffline", "",
				CS.System.Text.StringBuilder('{"score":' .. string.format("%d", score) .. '}'),
				function() go() end, function() go() end, false)
			if not good then
				go()
			end
		end)
	end)
	if not ok then
		GF_MOD_ERROR("theater boss score", err)
	end
end
