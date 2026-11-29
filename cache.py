class SegmentedLRU:
    def __init__(self, right_limit: int):
        self.right_limit = right_limit
        self.left = []
        self.right = []

    def add_loaded(self, sector: int):
        # put loaded sector at the beginning of left segment
        self.left.insert(0, sector)

    def touch(self, sector: int):
        # renew pos of the sector when re-aplying
        if sector in self.left:
            self.left.remove(sector)
        else:
            self.right.remove(sector)

        self.right.insert(0, sector)

        if len(self.right) > self.right_limit:
            demoted = self.right.pop()
            self.left.insert(0, demoted)

    def pop_victim(self):
        #choose and delete last sector of left segment
        if not self.left:
            return None

        return self.left.pop()

    def __str__(self):
        return f"left={self.left}, right={self.right}"