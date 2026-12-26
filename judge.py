"""Decides whether a candidate drum hit is real. Trained on the annotated songs of MDB Drums."""
import numpy as np


class Judge:
    def fit(self, X, y, w):
        from sklearn.ensemble import ExtraTreesClassifier, HistGradientBoostingClassifier
        self.a = HistGradientBoostingClassifier(max_iter=180, learning_rate=.06, max_leaf_nodes=15, min_samples_leaf=25,
                                                l2_regularization=2, random_state=0).fit(X, y, w)
        self.b = ExtraTreesClassifier(200, min_samples_leaf=3, max_features=.4, n_jobs=8, random_state=0).fit(X, y, w)
        self.b.n_jobs = 1        # single small batches: threads only add delay
        return self

    def predict_proba(self, X):
        return (self.a.predict_proba(X) + self.b.predict_proba(X)) / 2
