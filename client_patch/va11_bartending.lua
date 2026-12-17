-- [gf-offline] VA-11 HALL-A bartending: the story lines tagged <va11> open the drink-mixing game again.
-- The game's own patch for it (luapatch collaboration/Va11/AVGController) was taken out of PatchList after the
-- event; this is its story hook only. A line "<text>+<va11><perfect>N<good>M" shows <text>, then opens
-- Va11Prefabs/VA11Hall-AMenu (its LuaBehaviour runs collaboration/Va11/OpenVa11, still in the bundle). The game
-- reports through PlayerPrefs: VA11Perfect / VA11Good / VA11expectLine in, VA11Branch (the branch to play) out.
-- Left out of the old patch: Awake (3060/AVGController hooks it), CheckContainsRichText (all stories use it),
-- Start / DestoryAVG (the event's sidebar) and the café, badge and event panel scripts (two of their methods are
-- gone from the final client).

-- Only with the collab_events mod on.
if GF_MOD_ON("collab_events") then
	local ok, err = pcall(function()
		local util = require 'xlua.util'
		xlua.private_accessible(CS.AVGController)
		local prefs = CS.UnityEngine.PlayerPrefs
		local TAG, PICKED = '<va11>', -11
		local opened = false

		local function split(s, sep)
			local out, i = {}, 1
			while true do
				local at = string.find(s, sep, i, true)
				if not at then
					out[#out + 1] = string.sub(s, i)
					return out
				end
				out[#out + 1] = string.sub(s, i, at - 1)
				i = at + #sep
			end
		end

		local function between(s, from, to)
			local a = string.find(s, from, 1, true)
			if not a then
				return nil
			end
			local b = to and string.find(s, to, a, true) or nil
			return string.sub(s, a + #from, b and b - 1 or #s)
		end

		local function set_ui(self, on)
			for _, name in ipairs({ 'AutoPlay', 'ShowLog', 'Skip' }) do
				local t = self.transform:Find(name)
				if t ~= nil and (on == false or name ~= 'Skip') then
					t.gameObject:SetActive(on)
				end
			end
		end

		util.hotfix_ex(CS.AVGController, 'InitializeData', function(self, str)
			self:InitializeData(str)
			local e = self.linkedListData:GetEnumerator()
			while e:MoveNext() do
				if string.find(e.Current.content or '', TAG, 1, true) then
					local skip = self.transform:Find('Skip')
					if skip ~= nil then
						skip.gameObject:SetActive(false)    -- skipping would pass the game and its branch
					end
					break
				end
			end
		end)

		util.hotfix_ex(CS.AVGController, 'InitDialogueContent', function(self)
			local node = self.currentNode.Value
			local line = node.content or ''
			local at = string.find(line, '+' .. TAG, 1, true)
			if not at then
				return self:InitDialogueContent()
			end
			local shown, game = string.sub(line, 1, at - 1), string.sub(line, at + 1)
			local parts = {}
			for i, piece in ipairs(split(shown, '+')) do
				parts[i] = self:CheckContainsRichText(piece)
			end
			self.arrAVGContent = parts
			prefs.SetString('VA11Perfect', between(game, '<perfect>', '<good>') or '-1')
			prefs.SetString('VA11Good', between(game, '<good>') or '-1')
			prefs.SetString('VA11expectLine', shown)
			if string.find(game, '<perfect>', 1, true) then
				node.selectNum = PICKED
			end
			node.content = shown
			self.textDialogueName.text = node.dialogueName
			self:DialogueShowContent()
			self.canDialoguePlay = true
		end)

		util.hotfix_ex(CS.AVGController, 'DialogueShowContent', function(self)
			local node = self.currentNode ~= nil and self.currentNode.Value or nil
			if node ~= nil and node.selectNum == PICKED and not self.isTypeWriterPlaying
					and self.arrAVGContent ~= nil and self.curContentId > self.arrAVGContent.Length - 1
					and not self:isExistBranch(node) then
				self.curContentId, self.curWordCount, self.canDialoguePlay = 0, 0, false
				if self.isAutoPlay then
					self.isRecoverAuto = true
					self:OnClickAutoPlay()
				end
				set_ui(self, false)
				prefs.SetString('VA11Branch', '-1')
				opened = true
				local menu = CS.UnityEngine.Object.Instantiate(CS.ResManager.GetObjectByPath('Va11Prefabs/VA11Hall-AMenu'))
				menu.transform:SetParent(self.transform, false)
				return
			end
			self:DialogueShowContent()
		end)

		util.hotfix_ex(CS.AVGController, 'FixedUpdate', function(self)
			if opened then
				local branch = prefs.GetString('VA11Branch', '-1')
				if branch ~= '-1' then
					opened = false
					local n = tonumber(branch) or 0
					self.currentBranchNum = n
					if n ~= 0 then
						self.lastBranchNode = self.currentNode
					end
					self.currentNode.Value.selectNum = n
					prefs.SetString('VA11Branch', '-1')
					prefs.SetString('VA11Perfect', '-1')
					prefs.SetString('VA11Good', '-1')
					set_ui(self, true)
					if self.isRecoverAuto then
						self.isRecoverAuto = false
						self:OnClickAutoPlay()
					end
					self:PlayDialogueBoxDisappear()
				end
			end
			self:FixedUpdate()
		end)
	end)
	if not ok then
		GF_MOD_ERROR("va11 bartending", err)
	end
end
