"""A problem the board already explains.

When a building-wide cause is known (pump work, a provider outage), a guest who reports it should hear the
cause and the time at once. Walking them through thermostat checks would waste their time and open a second
ticket for something a team already owns.
"""

# Playbook issue types and the board category that can explain them.
CATEGORY = {'heating': 'Heating', 'wifi': 'Internet', 'access': 'Access'}


class KnownIncidents:
    def __init__(self, board, repo, zone):
        self.board, self.repo, self.zone = board, repo, zone

    def find(self, unit_id, issue_type):
        """The open board case whose known cause covers this flat, or None."""
        category = CATEGORY.get(issue_type)
        if not category or not unit_id:
            return None
        building = (self.repo.unit(unit_id) or {}).get('parent')
        for case_id, ids in self.board.ids().items():
            other = ids['unit_id']
            # A building-wide cause reaches every flat in it; a cause found in one flat says nothing about its neighbours.
            covers = other == unit_id or (ids['scope'] == 'building' and building and other
                                          and (self.repo.unit(other) or {}).get('parent') == building)
            if not covers:
                continue
            document = self.board.case(case_id, self.zone)
            cause = (document.get('shared') or {}).get('cause')
            if document.get('cat') == category and cause:
                return {'case_id': case_id, 'cause': cause}
        return None

    def told(self, incident, first_name, where):
        """Put on the board case that the guest now knows, so nobody tells them twice."""
        case_id = incident['case_id']
        document = self.board.case(case_id, self.zone)
        self.board.add_message(case_id, 'AI agent', 'auto', f"Told {first_name} {where}: {incident['cause']}.", self.zone)
        for task in document['tasks']:
            if task['state'] == 'open' and task['text'].startswith(f'Tell {first_name}'):
                # The owner starts with "AI" so the board reads the task as handled without a person.
                self.board.tick_task(case_id, task['id'], 'done', f'AI agent, {where}')
        step = document.get('next') or {}
        # Only a decision that is nothing but "tell the guest" is the AI's to take; anything costing money stays with a person.
        if step.get('needs') == 'click' and not step.get('alt') and str(step.get('label', '')).startswith(f'Tell {first_name}'):
            self.board.decide(case_id, {'way': 'main', 'time': None}, 'AI agent')
