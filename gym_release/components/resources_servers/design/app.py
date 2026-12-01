from gym_release.design_server import DesignJudge
from nemo_gym.utils import is_nemo_gym_fastapi_entrypoint

if __name__ == "__main__" or is_nemo_gym_fastapi_entrypoint(__file__):
    app = DesignJudge.run_webserver()
